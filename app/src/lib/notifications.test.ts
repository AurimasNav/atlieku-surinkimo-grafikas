import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import i18n from '@/i18n';
import type { ScheduleData } from '@/lib/schedule';
import { allowExactAlarms, exactAlarmState, scheduleTestReminder, syncReminders, TEST_REMINDER_ID } from '@/lib/notifications';

import appConfig from '../../app.json';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';

jest.mock('expo-notifications', () => ({
  SchedulableTriggerInputTypes: { DATE: 'date' },
  AndroidImportance: { NONE: 0, HIGH: 4 },
  IosAuthorizationStatus: { PROVISIONAL: 3 },
  getPermissionsAsync: jest.fn(async () => ({ granted: true })),
  requestPermissionsAsync: jest.fn(async () => ({ granted: true })),
  getNotificationChannelAsync: jest.fn(async () => ({ id: 'pickup-reminders', importance: 4 })),
  getAllScheduledNotificationsAsync: jest.fn(async () => []),
  cancelScheduledNotificationAsync: jest.fn(async () => undefined),
  cancelAllScheduledNotificationsAsync: jest.fn(async () => undefined),
  scheduleNotificationAsync: jest.fn(async () => 'id'),
  setNotificationCategoryAsync: jest.fn(async () => undefined),
  getExactAlarmPermissionsAsync: jest.fn(async () => ({ granted: false })),
  requestExactAlarmPermissionsAsync: jest.fn(async () => ({ granted: true })),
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
    const result = await scheduleTestReminder(new Date('2026-11-30T09:00:00'));

    // 9:02 plus Android's window for an inexact alarm (75% of the 2 minutes): 9:03:30, so 9:04.
    expect(result).toEqual({ status: 'scheduled', by: new Date('2026-11-30T09:04:00') });
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledTimes(1);
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledWith({
      identifier: TEST_REMINDER_ID,
      content: { title: 'Test reminder', body: 'The test reminder got through.', data: { type: 'test' } },
      trigger: { type: 'date', date: new Date('2026-11-30T09:02:00'), channelId: 'pickup-reminders' },
    });
  });

  it('rounds the latest arrival up to the next minute', async () => {
    // Fires at 9:02:50, may come until 9:04:20.
    const result = await scheduleTestReminder(new Date('2026-11-30T09:00:50'));
    expect(result).toEqual({ status: 'scheduled', by: new Date('2026-11-30T09:05:00') });
  });

  it('asks for the permission and schedules nothing when it is refused', async () => {
    mocked.getPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);
    mocked.requestPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);

    expect(await scheduleTestReminder()).toEqual({ status: 'off' });
    expect(mocked.requestPermissionsAsync).toHaveBeenCalled();
    expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
  });

  it('says notifications are off when only the reminders channel is switched off', async () => {
    mocked.getNotificationChannelAsync.mockResolvedValueOnce({ id: 'pickup-reminders', importance: 0 } as never);

    expect(await scheduleTestReminder()).toEqual({ status: 'off' });
    expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
  });
});

describe('syncReminders', () => {
  const kauno = { eldership: 'ringaudu', eldershipName: 'Ringaudų sen.', town: 'Karkiškių k.', street: 'Ganyklų g.', house: '2' };
  const data: ScheduleData = {
    schemaVersion: 1,
    generatedAt: '2026-11-30T04:00:00Z',
    source: '',
    coverage: {},
    areas: [],
    locations: [],
    personals: [
      {
        key: 'ringaudu|Karkiškių k.|Ganyklų g.|2',
        generatedAt: '2026-11-30T04:00:00Z',
        areas: [{ id: 'kauno-household', kind: 'household', name: 'kas 14 dienų', dates: ['2026-12-01', '2026-12-15'], current: true }],
      },
    ],
  };

  beforeEach(() => {
    useSettings.setState({
      place: { kauno, choices: {} },
      placeId: 'home',
      otherPlaces: [],
      reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }] },
    });
    useSchedule.setState({ data });
  });

  it('replaces the planned reminders but keeps a pending test reminder', async () => {
    mocked.getAllScheduledNotificationsAsync.mockResolvedValueOnce([
      { identifier: 'planned-1' },
      { identifier: TEST_REMINDER_ID },
      { identifier: 'planned-2' },
    ] as never);

    const planned = await syncReminders(new Date('2026-11-30T09:00:00'));

    expect(mocked.cancelAllScheduledNotificationsAsync).not.toHaveBeenCalled();
    expect(mocked.cancelScheduledNotificationAsync.mock.calls.map(([id]) => id).sort()).toEqual(['planned-1', 'planned-2']);
    // The new plan: the evenings before 1 and 15 December (and possibly the final "open the app").
    const dates = mocked.scheduleNotificationAsync.mock.calls.map(([request]) => (request.trigger as { date: Date }).date);
    expect(dates).toEqual(expect.arrayContaining([new Date('2026-11-30T19:00:00'), new Date('2026-12-14T19:00:00')]));
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledTimes(planned);
    // Every old reminder is cancelled before the first new one is scheduled.
    const firstScheduled = Math.min(...mocked.scheduleNotificationAsync.mock.invocationCallOrder);
    expect(Math.max(...mocked.cancelScheduledNotificationAsync.mock.invocationCallOrder)).toBeLessThan(firstScheduled);
  });
});

describe('exact alarms', () => {
  /** jest-expo runs the tests as iOS; these need an Android version. */
  const onAndroid = (version: number) => {
    jest.replaceProperty(Platform, 'OS', 'android');
    jest.spyOn(Platform, 'Version', 'get').mockReturnValue(version);
  };
  const exact = (granted: boolean) => mocked.getExactAlarmPermissionsAsync.mockResolvedValue({ granted } as never);

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('has nothing to allow on iOS or before Android 12', async () => {
    expect(await exactAlarmState()).toBe('not-needed');
    onAndroid(30);
    expect(await exactAlarmState()).toBe('not-needed');
    expect(await allowExactAlarms()).toBe(true);
    expect(mocked.getExactAlarmPermissionsAsync).not.toHaveBeenCalled();
    expect(mocked.requestExactAlarmPermissionsAsync).not.toHaveBeenCalled();
  });

  it.each([31, 34, 36])('reads "Alarms & reminders" on Android API %i', async (version) => {
    onAndroid(version);
    exact(true);
    expect(await exactAlarmState()).toBe('on');
    exact(false);
    expect(await exactAlarmState()).toBe('off');
  });

  it("opens the phone's page only while the access is off, and says what the user chose", async () => {
    onAndroid(34);
    exact(true);
    expect(await allowExactAlarms()).toBe(true);
    expect(mocked.requestExactAlarmPermissionsAsync).not.toHaveBeenCalled();

    exact(false);
    expect(await allowExactAlarms()).toBe(true);
    mocked.requestExactAlarmPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);
    expect(await allowExactAlarms()).toBe(false);
    expect(mocked.requestExactAlarmPermissionsAsync).toHaveBeenCalledTimes(2);
  });

  it('declares the user-granted SCHEDULE_EXACT_ALARM, and not the Play-restricted USE_EXACT_ALARM', () => {
    // requestExactAlarmPermissionsAsync rejects without the declaration.
    const { permissions, blockedPermissions } = appConfig.expo.android;
    expect(permissions).toContain('android.permission.SCHEDULE_EXACT_ALARM');
    expect(permissions).not.toContain('android.permission.USE_EXACT_ALARM');
    expect(blockedPermissions).not.toContain('android.permission.SCHEDULE_EXACT_ALARM');
  });
});
