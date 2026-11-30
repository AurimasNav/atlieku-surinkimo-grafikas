import * as Notifications from 'expo-notifications';

import i18n from '@/i18n';
import { scheduleTestReminder, syncReminders, TEST_REMINDER_ID } from '@/lib/notifications';
import { useSettings } from '@/store/settings';

jest.mock('expo-notifications', () => ({
  SchedulableTriggerInputTypes: { DATE: 'date' },
  AndroidImportance: { HIGH: 4 },
  IosAuthorizationStatus: { PROVISIONAL: 3 },
  getPermissionsAsync: jest.fn(async () => ({ granted: true })),
  requestPermissionsAsync: jest.fn(async () => ({ granted: true })),
  getAllScheduledNotificationsAsync: jest.fn(async () => []),
  cancelScheduledNotificationAsync: jest.fn(async () => undefined),
  cancelAllScheduledNotificationsAsync: jest.fn(async () => undefined),
  scheduleNotificationAsync: jest.fn(async () => 'id'),
  setNotificationCategoryAsync: jest.fn(async () => undefined),
}));
jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/widget/update', () => ({ updateWidgets: jest.fn(async () => undefined) }));

const mocked = jest.mocked(Notifications);

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  jest.clearAllMocks();
  useSettings.setState({ language: 'en' });
});

describe('scheduleTestReminder', () => {
  it('schedules one notification two minutes ahead, on the reminders channel', async () => {
    const now = new Date('2026-11-30T09:00:00');
    const arrives = await scheduleTestReminder(now);

    expect(arrives).toEqual(new Date('2026-11-30T09:02:00'));
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledTimes(1);
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledWith({
      identifier: TEST_REMINDER_ID,
      content: { title: 'Test reminder', body: 'Reminders work on this phone.', data: { type: 'test' } },
      trigger: { type: 'date', date: new Date('2026-11-30T09:02:00'), channelId: 'pickup-reminders' },
    });
  });

  it('asks for the permission and schedules nothing when it is refused', async () => {
    mocked.getPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);
    mocked.requestPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);

    expect(await scheduleTestReminder()).toBeNull();
    expect(mocked.requestPermissionsAsync).toHaveBeenCalled();
    expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
  });
});

describe('syncReminders', () => {
  it('replaces the planned reminders but keeps a pending test reminder', async () => {
    mocked.getAllScheduledNotificationsAsync.mockResolvedValueOnce([
      { identifier: 'planned-1' },
      { identifier: TEST_REMINDER_ID },
      { identifier: 'planned-2' },
    ] as never);

    await syncReminders(new Date('2026-11-30T09:00:00'));

    expect(mocked.cancelAllScheduledNotificationsAsync).not.toHaveBeenCalled();
    expect(mocked.cancelScheduledNotificationAsync.mock.calls.map(([id]) => id).sort()).toEqual(['planned-1', 'planned-2']);
  });
});
