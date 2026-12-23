import { toIsoDate } from '@/lib/dates';

/**
 * A phone for the tests: it holds what the app schedules and shows it when the clock gets there.
 * `jest.mock('expo-notifications', () => require('../test/fake-phone').notifications)`.
 */
type Content = { title?: string | null; body?: string | null; data?: Record<string, unknown> };
type Request = { identifier: string; content: Content; trigger: { date?: Date } | null };

export const phone = {
  allowed: true,
  scheduled: new Map<string, Request>(),
  /** Everything it showed, as "<month>-<day> <hour>:<minute> <title> | <body>". */
  shown: [] as string[],
  /** What the user hasn't swiped away. */
  tray: new Map<string, Content>(),
  /** The tap the app was started with. */
  opened: null as unknown,
  /** Something else happens in the app while it shows a notification. */
  onShow: undefined as (() => void) | undefined,
  /** A tap while the app is open. */
  tap: (_response: unknown): void => {},
};

const show = ({ identifier, content }: Request, at: Date) => {
  const time = `${toIsoDate(at).slice(5)} ${at.getHours()}:${String(at.getMinutes()).padStart(2, '0')}`;
  phone.shown.push(`${time} ${content.title} | ${content.body}`);
  phone.tray.set(identifier, content);
  phone.onShow?.();
};

/** The clock reaches `now`: the alarms due by then are shown, `late` hours after their time. */
export function deliver(now: Date, late = 0): void {
  const due = [...phone.scheduled.values()].filter(({ trigger }) => trigger!.date!.getTime() + late * 3_600_000 <= now.getTime());
  for (const request of due.sort((a, b) => a.trigger!.date!.getTime() - b.trigger!.date!.getTime())) {
    phone.scheduled.delete(request.identifier);
    show(request, request.trigger!.date!);
  }
}

export function resetPhone(): void {
  phone.allowed = true;
  phone.scheduled.clear();
  phone.shown = [];
  phone.tray.clear();
  phone.opened = null;
  phone.onShow = undefined;
}

export const notifications = {
  SchedulableTriggerInputTypes: { DATE: 'date' },
  AndroidImportance: { NONE: 0, HIGH: 4 },
  IosAuthorizationStatus: { PROVISIONAL: 3 },
  getPermissionsAsync: async () => ({ granted: phone.allowed }),
  getAllScheduledNotificationsAsync: async () => [...phone.scheduled.values()],
  cancelScheduledNotificationAsync: async (id: string) => {
    phone.scheduled.delete(id);
  },
  scheduleNotificationAsync: async (request: Request) => {
    // Without a date it's shown right away, and isn't among the scheduled ones.
    if (request.trigger?.date) phone.scheduled.set(request.identifier, request);
    else show(request, new Date());
    return request.identifier;
  },
  dismissNotificationAsync: async (id: string) => {
    phone.tray.delete(id);
  },
  setNotificationCategoryAsync: async () => undefined,
  setNotificationChannelAsync: async () => undefined,
  setNotificationHandler: () => undefined,
  addNotificationResponseReceivedListener: (listener: (response: unknown) => void) => {
    phone.tap = listener;
    return { remove: () => {} };
  },
  getLastNotificationResponse: () => phone.opened,
  clearLastNotificationResponse: () => {
    phone.opened = null;
  },
};
