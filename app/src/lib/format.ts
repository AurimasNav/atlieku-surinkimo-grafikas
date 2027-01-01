import { useTranslation } from 'react-i18next';

import { daysBetween, parseIsoDate } from './dates';
import type { ReminderTime } from './reminders';

/**
 * When the bins must be out on the pickup day: the earliest hour any company names (Trakų r.; most
 * say 7:00). The reminders and the calendar file name it.
 */
export const PUT_OUT_BY = { hour: 6, minute: 0 };

/** Reminder times offered in setup and settings: the morning ones are before `PUT_OUT_BY`. */
export const REMINDER_TIMES: Record<ReminderTime['daysBefore'], [number, number][]> = {
  1: [
    [17, 0],
    [18, 0],
    [19, 0],
    [20, 0],
    [21, 0],
  ],
  0: [
    [4, 30],
    [5, 0],
    [5, 30],
  ],
};

/**
 * Offered for a shared calendar: its alarms are often for planning, so the day before starts in
 * the morning.
 */
export const CALENDAR_TIMES: typeof REMINDER_TIMES = {
  1: [
    [7, 0],
    [12, 0],
    [19, 0],
    [20, 0],
    [21, 0],
  ],
  0: REMINDER_TIMES[0],
};

export const formatTime = (hour: number, minute: number) => `${hour}:${String(minute).padStart(2, '0')}`;

export const capitalize = (text: string) => text.charAt(0).toLocaleUpperCase() + text.slice(1);

/**
 * Weekday, month and day as the language writes them inside a sentence: "Thursday, October 15",
 * "spalio 15 d., ketvirtadienis", "четверг, 15 октября".
 */
export const longDate = (lang: string, iso: string) =>
  new Intl.DateTimeFormat(lang, { weekday: 'long', month: 'long', day: 'numeric' }).format(parseIsoDate(iso));

/** "Thu, December 4": a pickup date in a list of changes. */
export const shortDayDate = (lang: string, iso: string) =>
  new Intl.DateTimeFormat(lang, { weekday: 'short', month: 'long', day: 'numeric' }).format(parseIsoDate(iso));

/** "October 15" */
export const dayMonth = (lang: string, iso: string) =>
  new Intl.DateTimeFormat(lang, { month: 'long', day: 'numeric' }).format(parseIsoDate(iso));

/** Locale-aware date helpers bound to the current app language. */
export function useDateFormat() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const format = (iso: string, options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat(lang, options).format(parseIsoDate(iso));

  return {
    /** "Thursday, October 15", capitalised to stand on its own, e.g. under "Tomorrow" */
    long: (iso: string) => capitalize(longDate(lang, iso)),
    /** The same inside a sentence, e.g. after "Next:" ("Kitas: spalio 15 d., ketvirtadienis") */
    longInSentence: (iso: string) => longDate(lang, iso),
    /** "October 15" */
    dayMonth: (iso: string) => dayMonth(lang, iso),
    /** "October 15", plus the year only when it isn't this year. */
    dayMonthYear: (iso: string) =>
      Number(iso.slice(0, 4)) === new Date().getFullYear()
        ? dayMonth(lang, iso)
        : format(iso, { year: 'numeric', month: 'long', day: 'numeric' }),
    /** "Oct 15" */
    short: (iso: string) => format(iso, { month: 'short', day: 'numeric' }),
    /** "Thu" */
    weekday: (iso: string) => capitalize(format(iso, { weekday: 'short' })).replace('.', ''),
    /** "15" */
    day: (iso: string) => String(parseIsoDate(iso).getDate()),
    /** Month heading: "October", plus the year only when it isn't this year. */
    month: (iso: string) =>
      capitalize(
        Number(iso.slice(0, 4)) === new Date().getFullYear()
          ? format(iso, { month: 'long' })
          : format(iso, { month: 'long', year: 'numeric' }),
      ),
    /** "Today", "Tomorrow", "In 5 days" */
    relative: (iso: string) => {
      const days = daysBetween(new Date(), parseIsoDate(iso));
      if (days === 0) return t('home.today');
      if (days === 1) return t('home.tomorrow');
      return t('home.inDays', { count: days });
    },
  };
}
