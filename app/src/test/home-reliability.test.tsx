import Home from '@/app/index';
import i18n from '@/i18n';
import { syncReminders } from '@/lib/notifications';
import type { Pickup } from '@/lib/reminders';
import { useReminderActions, useReminderStatus } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/notifications', () => ({
  exactAlarmState: jest.fn(async () => 'not-needed'),
  hasNotificationPermission: jest.fn(async () => true),
  syncReminders: jest.fn(async () => 1),
}));
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const pickup: Pickup = { date: '2026-12-20', kinds: ['household'], place: 'home' };
const fireAt = new Date('2026-12-19T20:30:00');
const renderHome = () => renderRouter({ index: Home }, { initialUrl: '/' });

beforeAll(async () => { await i18n.changeLanguage('en'); });
beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
  jest.setSystemTime(new Date('2026-12-19T20:29:30'));
  const lastChecked = new Date().toISOString();
  useSettings.setState({ onboarded: true, placeId: 'home', place: { locationId: 'town', choices: {} }, otherPlaces: [] });
  useSchedule.setState({
    data: {
      schemaVersion: 1, generatedAt: lastChecked, coverage: {}, source: '',
      areas: [{ id: 'a', name: 'Town', provider: 'region', kind: 'household', dates: [pickup.date] }],
      locations: [{ id: 'town', name: 'Town', type: 'k.', district: 'District', provider: 'region', schedule: { household: { area: 'a' } } }],
    },
    lastChecked, regions: { url: { providers: ['region'], checkedAt: lastChecked } },
    changes: [], refreshing: false, error: null,
  });
  useReminderActions.setState({ done: [], snoozed: [] });
  useReminderStatus.setState({ failed: false, alarms: [{ type: 'pickup', fireAt, pickup }] });
});
afterEach(() => { jest.useRealTimers(); });

it('shows the scheduled time until it passes and then reports no pending reminder', async () => {
  await renderHome();
  expect(screen.getByText(/Next reminder on .*8:30/)).toBeOnTheScreen();
  expect(screen.getByText(/Last checked/)).toBeOnTheScreen();
  await act(async () => { jest.advanceTimersByTime(31_000); });
  expect(screen.getByText(i18n.t('home.noPending'))).toBeOnTheScreen();
});

it('undoes a completed pickup and requests a new plan', async () => {
  useReminderActions.getState().markDone(pickup);
  await renderHome();
  expect(screen.getByText(i18n.t('home.markedDone'))).toBeOnTheScreen();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('home.undoDone'))));
  expect(useReminderActions.getState().done).toEqual([]);
  expect(syncReminders).toHaveBeenCalledTimes(1);
});

it('offers a retry instead of a scheduled time after a partial failure', async () => {
  useReminderStatus.setState({ failed: true, alarms: undefined });
  await renderHome();
  expect(screen.getByText(i18n.t('home.reminderFailure'))).toBeOnTheScreen();
  expect(screen.queryByText(/Next reminder on/)).toBeNull();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('common.retry'))));
  expect(syncReminders).toHaveBeenCalledTimes(1);
});

it('does not present a primary success as a successful check of a legacy regional file', async () => {
  useSchedule.setState({ regions: { url: { providers: ['region'], checkedAt: null } } });
  await renderHome();
  expect(screen.getByText(i18n.t('home.refreshFailed'))).toBeOnTheScreen();
  expect(screen.queryByText(/Last checked/)).toBeNull();
});
