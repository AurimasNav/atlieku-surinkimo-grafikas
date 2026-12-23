/** The notification that asks for a tap before Android pauses an app nobody opened for months. */
import { requireOptionalNativeModule } from 'expo';
import { Platform } from 'react-native';

import i18n from '@/i18n';
import { useReminderActions } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { deliver, phone, resetPhone } from '@/test/fake-phone';

import { handleReminderAction, syncReminders } from './notifications';
import { isPausedIfUnused } from './unused-app';

jest.mock('expo', () => ({ ...jest.requireActual('expo'), requireOptionalNativeModule: jest.fn() }));
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('expo-notifications', () => require('../test/fake-phone').notifications);
jest.mock('@/widget/update', () => ({ updateWidgets: jest.fn(async () => undefined) }));
jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));

const EVENING = { daysBefore: 1 as const, hour: 18, minute: 30 };
let paused: boolean;

/** jest-expo runs the tests as iOS. */
const onAndroid = (version: number) => {
  jest.replaceProperty(Platform, 'OS', 'android');
  jest.spyOn(Platform, 'Version', 'get').mockReturnValue(version);
};
/** Every 12 hours, as in the background, the app re-plans; alarms come in between. */
const live = async (from: string, to: string, late = 0) => {
  for (const now = new Date(from); now <= new Date(to); now.setHours(now.getHours() + 12)) {
    deliver(now, late);
    await syncReminders(new Date(now));
  }
};
const nudges = () => phone.shown.filter((line) => line.includes('Do you still need')).map((line) => line.split(' ').slice(0, 2).join(' '));

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  resetPhone();
  paused = true;
  onAndroid(34);
  jest.mocked(requireOptionalNativeModule).mockReturnValue({ isPausedIfUnused: () => paused });
  useReminderActions.setState({ done: [], snoozed: [], ends: [], lost: [], usedAt: new Date('2026-12-31T12:00:00').toISOString() });
  useSettings.setState({
    language: 'en',
    place: { locationId: 'village', choices: {} },
    placeId: 'home',
    otherPlaces: [],
    reminder: { times: [EVENING] },
  });
  useSchedule.setState({
    data: {
      schemaVersion: 1,
      generatedAt: '',
      source: '',
      coverage: {},
      areas: [{ id: 'h', kind: 'household', name: 'h', dates: ['2027-06-01', '2027-12-01'] }],
      locations: [{ id: 'village', name: 'Kaimas', type: 'k.', district: 'Kaimo', schedule: { household: { area: 'h' } } }],
    },
  });
});

afterEach(() => {
  jest.restoreAllMocks();
});

it('comes 60 days after the last use, and once more before Android pauses the app', async () => {
  await live('2026-12-31T13:00:00', '2027-05-20T12:00:00');
  expect(nudges()).toEqual(['03-01 18:30', '03-21 18:30']);
  expect(phone.shown[0]).toContain("If so, tap here. If you don't open the app for about three months, Android pauses it");
});

it('starts anew each time the app is opened or a button of a reminder is pressed', async () => {
  await live('2026-12-31T13:00:00', '2027-02-10T12:00:00');
  useReminderActions.getState().markUsed(new Date('2027-02-10T12:00:00'));
  await live('2027-02-10T13:00:00', '2027-03-31T12:00:00');
  expect(nudges()).toEqual([]);
  await handleReminderAction(
    {
      actionIdentifier: 'done',
      notification: {
        request: { identifier: 'x', content: { data: { type: 'pickup', date: '2027-03-31', kinds: ['household'], place: 'home' } } },
      },
    } as never,
    new Date('2027-03-31T12:00:00'),
  );
  expect([...phone.scheduled.keys()].filter((id) => id.startsWith('unused-app'))).toEqual([
    `unused-app-${new Date('2027-05-30T18:30:00').getTime()}`,
  ]);
});

it('comes once when the phone delivers it hours late', async () => {
  await live('2026-12-31T13:00:00', '2027-03-15T12:00:00', 14);
  expect(nudges()).toEqual(['03-01 18:30']);
});

it('comes a month after an update of an app that may have been unused for long', async () => {
  useReminderActions.setState({ usedAt: undefined });
  await live('2027-01-10T13:00:00', '2027-02-20T12:00:00');
  expect(nudges()).toEqual(['02-09 18:30']);
});

it('remembers the last use when the app is closed', () => {
  const { partialize } = useReminderActions.persist.getOptions();
  expect(partialize?.(useReminderActions.getState())).toMatchObject({ usedAt: new Date('2026-12-31T12:00:00').toISOString() });
});

it.each<[string, () => void]>([
  ['the user turned the pausing off', () => (paused = false)],
  ['Android is older than 12', () => onAndroid(30)],
  ['the phone is an iPhone', () => jest.replaceProperty(Platform, 'OS', 'ios')],
  ['the build lacks the native module', () => jest.mocked(requireOptionalNativeModule).mockReturnValue(null)],
  ['all reminders are off', () => useSettings.setState({ reminder: { times: [] } })],
  ['no place is chosen', () => useSettings.setState({ place: null })],
])('does not come when %s', async (_, change) => {
  change();
  await live('2026-12-31T13:00:00', '2027-04-30T12:00:00');
  expect(nudges()).toEqual([]);
  expect([...phone.scheduled.keys()].filter((id) => id.startsWith('unused-app'))).toEqual([]);
});

it('goes away when the user turns the pausing off', async () => {
  await syncReminders(new Date('2027-01-01T12:00:00'));
  const before = [...phone.scheduled.keys()];
  paused = false;
  await syncReminders(new Date('2027-01-01T13:00:00'));
  expect(before.filter((id) => !phone.scheduled.has(id))).toEqual([`unused-app-${new Date('2027-03-01T18:30:00').getTime()}`]);
});

it('reads the real state only where Android has one', () => {
  expect(isPausedIfUnused()).toBe(true);
  expect(requireOptionalNativeModule).toHaveBeenCalledWith('UnusedApp');
  paused = false;
  expect(isPausedIfUnused()).toBe(false);
});
