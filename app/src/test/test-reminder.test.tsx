/**
 * Settings' "Send a test reminder": what the user sees after pressing it, with notifications on
 * and off.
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
  TEST_REMINDER_DELAY_MINUTES: 2,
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

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  schedule.mockReset();
  useSettings.setState({ onboarded: true, placeId: 'home', otherPlaces: [] });
});

const press = async () => {
  await renderRouter(routes, { initialUrl: '/settings' });
  expect(await screen.findByText(i18n.t('settings.testReminderHint', { minutes: 2 }))).toBeOnTheScreen();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('settings.testReminder'))));
};

it('says when the test reminder arrives and what to do meanwhile', async () => {
  schedule.mockResolvedValue(new Date(2026, 10, 30, 9, 2));
  await press();

  expect(schedule).toHaveBeenCalledTimes(1);
  expect(screen.getByText(i18n.t('settings.testReminderSent', { time: '9:02' }))).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('settings.testReminderHint', { minutes: 2 }))).toBeNull();
});

it('sends to the phone settings when notifications are off', async () => {
  schedule.mockResolvedValue(null);
  const openSettings = jest.spyOn(Linking, 'openSettings').mockResolvedValue(undefined);
  await press();

  expect(screen.getByText(i18n.t('settings.testReminderOff'))).toBeOnTheScreen();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('common.openSettings'))));
  expect(openSettings).toHaveBeenCalled();
});
