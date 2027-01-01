import { File, Paths } from 'expo-file-system';
import * as Sharing from 'expo-sharing';
import { Platform } from 'react-native';

import i18n, { resolveLanguage } from '@/i18n';
import { allPlaces, type SavedPlace, useSettings } from '@/store/settings';

import { toIsoDate } from './dates';
import { formatTime, PUT_OUT_BY } from './format';
import { buildIcs } from './ics';
import { placeName } from './places';
import { type Pickup, type ReminderTime, timesFor, upcomingPickups } from './reminders';
import { placeKey, resolvePlace } from './resolve';
import type { ScheduleData } from './schedule';
import { normalizeForSearch } from './words';

export const canExportCalendar = Platform.OS !== 'web';

/** One of the user's places, or an address looked up to share its calendar, which has no id. */
export type SharedPlace = Pick<SavedPlace, 'name' | 'place'> & { id?: string };

/** What a calendar of the place has: its coming pickups, those of the user's own schedules too. */
export const calendarPickups = (data: ScheduleData | null, { place }: SharedPlace, now: Date): Pickup[] =>
  upcomingPickups(resolvePlace(data, place, toIsoDate(now)).areas, now);

/**
 * Writes the coming pickups of a place to a calendar file and opens the share sheet, to send it to
 * somebody or add it to the user's own calendar app. A snapshot: the calendar doesn't follow later
 * schedule changes. `times` are its alarms, by default the user's own reminders.
 * Returns false when there's nothing to export or sharing isn't available.
 */
export async function exportCalendar({
  data,
  shared,
  times,
  now = new Date(),
}: {
  data: ScheduleData | null;
  shared: SharedPlace;
  times?: ReminderTime[];
  now?: Date;
}): Promise<boolean> {
  if (!canExportCalendar || !(await Sharing.isAvailableAsync())) return false;
  const settings = useSettings.getState();
  const { reminder, language } = settings;
  const pickups = calendarPickups(data, shared, now);
  if (!shared.place || !pickups.length) return false;
  const isOnlyPlace = allPlaces(settings).filter((saved) => saved.place).every(({ id }) => id === shared.id);
  const t = i18n.getFixedT(resolveLanguage(language));
  const name = placeName(shared, data, now);
  const ics = buildIcs({
    pickups,
    // The same for everybody who shares this address. A place with only the user's own schedules
    // has no address, just its id.
    placeKey: placeKey(shared.place) || (shared.id ?? ''),
    // As in the reminders: only needed when there are several places.
    titlePlace: isOnlyPlace ? undefined : (name ?? t('custom.title')),
    kindName: (kind) => t(`kinds.${kind}`),
    timesFor: (kind) => times ?? timesFor(reminder, kind),
    description: [name, t('notifications.body', { time: formatTime(PUT_OUT_BY.hour, PUT_OUT_BY.minute) })]
      .filter(Boolean)
      .join('\n'),
    now,
  });
  const file = new File(Paths.cache, fileName(name));
  if (file.exists) file.delete();
  file.create();
  await file.write(ics);
  await Sharing.shareAsync(file.uri, {
    mimeType: 'text/calendar',
    UTI: 'com.apple.ical.ics',
    dialogTitle: t('share.title'),
  });
  return true;
}

/** "siuksliaveze-riese.ics": says which place it is for, without what a path or URL can't have. */
function fileName(place = ''): string {
  const slug = normalizeForSearch(place).replace(/[\s.,;:/\\|*?"'„“”<>#%&]+/g, '-').replace(/^-|-$/g, '');
  return `${['siuksliaveze', slug].filter(Boolean).join('-')}.ics`;
}
