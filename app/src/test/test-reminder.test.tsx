/**
 * Settings' "Send a test reminder": what the user sees after pressing it, with notifications on
 * and off, and when it can't be scheduled.
 */
import Settings from '@/app/settings';
import i18n from '@/i18n';
import { scheduleTestReminder } from '@/lib/notifications';
import { useSettings } from '@/store/settings';
import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import { Linking } from 'react-native';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/notifications', () => ({
  exactAlarmState: jest.fn(async () => 'not-needed'),
  allowExactAlarms: jest.fn(async () => true),
  TEST_REMINDER_WITHIN_MINUTES: 4,
  scheduleTestReminder: jest.fn(),
  hasNotificationPermission: jest.fn(async () => true),
  requestNotificationPermission: jest.fn(async () => true),
  notifyScheduleChanges: jest.fn(async () => undefined),
}));
jest.mock('@expo/ui/community/datetime-picker', () => ({ DateTimePicker: () => null }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const routes = { _layout: () => <Stack screenOptions={{ headerShown: false }} />, settings: Settings };
const schedule = jest.mocked(scheduleTestReminder);
const hint = () => i18n.t('settings.testReminderHint', { minutes: 4 });

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  schedule.mockReset();
  useSettings.setState({ onboarded: true, placeId: 'home', otherPlaces: [] });
});

const press = async () => {
  await renderRouter(routes, { initialUrl: '/settings' });
  expect(await screen.findByText(hint())).toBeOnTheScreen();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('settings.testReminder'))));
};

it('says by when the test reminder arrives, with the way to the phone settings', async () => {
  schedule.mockResolvedValue({ status: 'scheduled', by: new Date(2026, 10, 30, 9, 4) });
  const openSettings = jest.spyOn(Linking, 'openSettings').mockResolvedValue(undefined);
  await press();

  expect(schedule).toHaveBeenCalledTimes(1);
  expect(screen.getByText(i18n.t('settings.testReminderSent', { time: '9:04' }))).toBeOnTheScreen();
  expect(screen.queryByText(hint())).toBeNull();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('common.openSettings'))));
  expect(openSettings).toHaveBeenCalled();
});

it('sends to the phone settings when notifications are off', async () => {
  schedule.mockResolvedValue({ status: 'off' });
  const openSettings = jest.spyOn(Linking, 'openSettings').mockResolvedValue(undefined);
  await press();

  expect(screen.getByText(i18n.t('settings.testReminderOff'))).toBeOnTheScreen();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('common.openSettings'))));
  expect(openSettings).toHaveBeenCalled();
});

it("doesn't blame the settings when the test can't be scheduled", async () => {
  schedule.mockRejectedValue(new Error('ERR_NOTIFICATIONS_FAILED_TO_SCHEDULE'));
  await press();

  expect(screen.getByText(i18n.t('settings.testReminderFailed'))).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('settings.testReminderOff'))).toBeNull();
  expect(screen.queryByText(i18n.t('common.openSettings'))).toBeNull();
});
