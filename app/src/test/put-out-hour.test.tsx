/**
 * The hour the bins must be out by: next to it, the calendar file and the morning reminders the
 * app offers have to agree with what the reminders say.
 */
import Settings from '@/app/settings';
import i18n from '@/i18n';
import { exportCalendar } from '@/lib/export-calendar';
import { useSchedule } from '@/store/schedule';
import { allPlaces, useSettings } from '@/store/settings';
import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';

const mockWrite = jest.fn();
jest.mock('expo-file-system', () => ({
  Paths: { cache: 'cache' },
  File: jest.fn(() => ({ exists: false, create: jest.fn(), write: mockWrite, uri: 'file://x.ics' })),
}));
jest.mock('expo-sharing', () => ({ isAvailableAsync: jest.fn(async () => true), shareAsync: jest.fn(async () => undefined) }));
jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/notifications', () => ({
  TEST_REMINDER_WITHIN_MINUTES: 4,
  exactAlarmState: jest.fn(async () => 'on'),
  hasNotificationPermission: jest.fn(async () => true),
}));
jest.mock('@expo/ui/community/datetime-picker', () => ({ DateTimePicker: () => null }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const routes = { _layout: () => <Stack screenOptions={{ headerShown: false }} />, settings: Settings };
const evening = { daysBefore: 1 as const, hour: 19, minute: 0 };

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  useSettings.setState({
    onboarded: true,
    language: 'en',
    place: { choices: {}, custom: { household: { start: '2027-01-05', every: 2, unit: 'week' } } },
    reminder: { times: [evening] },
  });
  useSchedule.setState({ data: null });
});

it('offers morning reminders before it', async () => {
  await renderRouter(routes, { initialUrl: '/settings' });
  await act(async () => fireEvent.press(screen.getByText('Add another reminder')));
  expect(useSettings.getState().reminder.times).toEqual([evening, { daysBefore: 0, hour: 5, minute: 0 }]);
  for (const time of ['4:30', '5:00', '5:30']) expect(screen.getByText(time)).toBeTruthy();
  for (const time of ['6:00', '6:30']) expect(screen.queryByText(time)).toBeNull();
});

it('still shows a later time chosen before', async () => {
  useSettings.setState({ reminder: { times: [{ daysBefore: 0, hour: 6, minute: 30 }] } });
  await renderRouter(routes, { initialUrl: '/settings' });
  expect(await screen.findByText('6:30')).toBeTruthy();
  expect(useSettings.getState().reminder.times).toEqual([{ daysBefore: 0, hour: 6, minute: 30 }]);
});

it('is in the calendar file too', async () => {
  const shared = allPlaces(useSettings.getState())[0];
  expect(await exportCalendar({ data: null, shared, now: new Date('2027-01-04T08:00:00') })).toBe(true);
  expect(mockWrite.mock.calls[0][0]).toContain('DESCRIPTION:Put your bins out by 6:00.\r\n');
});
