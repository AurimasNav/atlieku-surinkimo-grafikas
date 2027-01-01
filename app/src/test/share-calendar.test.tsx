/**
 * Sharing the pickups with people who don't have the app: one press for the household, its own
 * alarm times for the calendar, and other addresses out of the way, without saving them.
 */
import ChooseAddress from '@/app/setup/address';
import ChooseRow from '@/app/setup/choose/[kind]';
import SetupDone from '@/app/setup/done';
import ChooseLocation from '@/app/setup/location';
import ChooseStreet from '@/app/setup/street';
import ShareCalendar from '@/app/share';
import FoundAddress from '@/app/share/found';
import ShareReminders from '@/app/share/reminders';
import i18n from '@/i18n';
import { personalsOf } from '@/lib/schedule';
import { useLookedUp } from '@/store/looked-up';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { File } from 'expo-file-system';
import { router, Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import { shareAsync } from 'expo-sharing';

const mockWrite = jest.fn();
jest.mock('expo-file-system', () => ({
  Paths: { cache: 'cache' },
  File: jest.fn(() => ({ exists: false, create: jest.fn(), write: mockWrite, uri: 'file://x.ics' })),
}));
jest.mock('expo-sharing', () => ({ isAvailableAsync: jest.fn(async () => true), shareAsync: jest.fn(async () => undefined) }));
jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/notifications', () => ({ requestNotificationPermission: jest.fn(async () => true) }));
const mockLocateHome = jest.fn();
jest.mock('@/lib/geolocate', () => ({ locateHome: () => mockLocateHome() }));
jest.mock('@expo/ui/community/datetime-picker', () => ({ DateTimePicker: () => null }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const routes = {
  _layout: () => <Stack screenOptions={{ headerShown: false }} />,
  'share/index': ShareCalendar,
  'share/found': FoundAddress,
  'share/reminders': ShareReminders,
  'setup/location': ChooseLocation,
  'setup/address': ChooseAddress,
  'setup/street': ChooseStreet,
  'setup/choose/[kind]': ChooseRow,
  'setup/done': SetupDone,
};
const custom = { household: { start: '2027-01-05', every: 2, unit: 'week' as const } };
const summerHouse = { id: 'p1', name: 'Summer house', place: { locationId: 'town', choices: {} } };

const open = () => renderRouter(routes, { initialUrl: '/share' });
/** Presses and lets the navigation it starts finish. */
async function press(text: string) {
  const element = await screen.findByText(text);
  await act(async () => fireEvent.press(element));
}
const search = (text: string) =>
  act(async () => fireEvent.changeText(screen.getByPlaceholderText(i18n.t('setup.locationPlaceholder')), text));
const triggers = (ics: string) => [...new Set(ics.match(/TRIGGER:.*/g))];
/** Presses "Share" and returns the calendar file it wrote. */
async function share(): Promise<string> {
  await press('Share');
  return mockWrite.mock.calls.at(-1)![0];
}

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers({ now: new Date('2027-01-04T08:00:00') });
  // Kauno r. isn't needed in most of these: its download just fails.
  globalThis.fetch = jest.fn(async () => ({ ok: false, status: 404, headers: { get: () => null } })) as unknown as typeof fetch;
  useLookedUp.setState({ place: null, personal: undefined });
  useSettings.setState({
    onboarded: true,
    language: 'en',
    placeId: 'home',
    placeName: undefined,
    place: { choices: {}, custom },
    otherPlaces: [],
    reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }] },
    calendarTimes: undefined,
  });
  useSchedule.setState({
    data: {
      schemaVersion: 1, generatedAt: '2027-01-01T00:00:00Z', coverage: {}, source: '',
      areas: [
        { id: 'a', name: 'Town', kind: 'household', dates: ['2027-01-05', '2027-01-19'] },
        { id: 'b', name: 'Lauko g.', kind: 'household', dates: ['2027-01-07'] },
        { id: 'p1', name: 'First', kind: 'packaging', dates: ['2027-01-08'] },
        { id: 'p2', name: 'Second', kind: 'packaging', dates: ['2027-01-09'] },
      ],
      locations: [
        { id: 'town', name: 'Town', type: 'k.', district: 'District', schedule: { household: { area: 'a' } } },
        {
          id: 'village', name: 'Village', type: 'k.', district: 'District', streets: [['lauko', 'Lauko g.'], ['misko', 'Miško g.']],
          schedule: { household: { area: 'a', streets: { lauko: ['b'] } }, packaging: { candidates: ['p1', 'p2'] } },
        },
      ],
    },
  });
});
afterEach(() => { jest.useRealTimers(); });

it("shares the user's own schedule in one press, as all-day events with the app's reminders", async () => {
  await open();
  expect(screen.getByText('My schedule')).toBeOnTheScreen();
  const ics = await share();
  expect(shareAsync).toHaveBeenCalledWith('file://x.ics', expect.objectContaining({ mimeType: 'text/calendar' }));
  expect(ics).toContain('DTSTART;VALUE=DATE:20270105\r\nDTEND;VALUE=DATE:20270106\r\nSUMMARY:Mixed waste\r\n');
  expect(ics).toContain('DTSTART;VALUE=DATE:20270119');
  expect(screen.getByText('Reminders: evening before 19:00')).toBeOnTheScreen();
  expect(triggers(ics)).toEqual(['TRIGGER:-PT5H']);
});

it('reminds at 7:00 the day before when the calendar has its own times, and leaves the app alone', async () => {
  await open();
  await press('Choose times');
  expect(screen.getByText('Day before')).toBeOnTheScreen();
  expect(triggers(await share())).toEqual(['TRIGGER:-PT17H']);
  await press('12:00');
  expect(triggers(await share())).toEqual(['TRIGGER:-PT12H']);
  expect(useSettings.getState().reminder.times).toEqual([{ daysBefore: 1, hour: 19, minute: 0 }]);
});

it('remembers the choice for the next schedule', async () => {
  useSettings.setState({ calendarTimes: [] });
  await open();
  expect(await share()).not.toContain('VALARM');
});

it("keeps a waste type's own reminders unless the calendar has its own", async () => {
  useSettings.setState({ reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }], kinds: { household: [] } } });
  await open();
  expect(await share()).not.toContain('VALARM');
  await press('Choose times');
  expect(await share()).toContain('TRIGGER:-PT17H');
});

it('keeps other places out of the way until asked, and then says which place it is', async () => {
  useSettings.setState({ otherPlaces: [summerHouse] });
  await open();
  expect(screen.queryByText('Summer house')).toBeNull();
  const home = await share();
  expect(home).toContain('SUMMARY:My schedule: Mixed waste');

  await press('Share another address');
  await press('Summer house');
  const other = await share();
  expect(other).toContain('SUMMARY:Summer house: Mixed waste');
  expect(other).toContain('DESCRIPTION:Summer house\\nPut your bins out by 6:00.');
  expect(File).toHaveBeenLastCalledWith('cache', 'siuksliaveze-summer-house.ics');
  // The same day in both: importing one must not replace the other.
  const uid = (ics: string) => ics.match(/UID:20270105-.*/)![0];
  expect(uid(other)).not.toBe(uid(home));
  // Only what is shared changes, not the place the app shows.
  expect(useSettings.getState().placeId).toBe('home');
});

it('says so when sharing fails, and clears it on the next try', async () => {
  jest.mocked(shareAsync).mockRejectedValueOnce(new Error('no app'));
  await open();
  await press('Share');
  expect(screen.getByText("Couldn't share the calendar. Try again.")).toBeOnTheScreen();
  await press('Share');
  expect(screen.queryByText("Couldn't share the calendar. Try again.")).toBeNull();
});

it('has nothing to press without dates', async () => {
  useSettings.setState({ place: { choices: {} } });
  await open();
  expect(screen.getByText(/No upcoming pickups/)).toBeOnTheScreen();
  expect(screen.queryByText('Share')).toBeNull();
});

describe('an address that is not one of the places', () => {
  const settingsBefore = () => {
    const { place, placeId, otherPlaces, calendarTimes, reminder } = useSettings.getState();
    return { place, placeId, otherPlaces, calendarTimes, reminder };
  };

  it('is found with the setup questions and shared with its own reminders, and is not saved', async () => {
    const before = settingsBefore();
    const app = await open();
    // One saved place: nothing to choose from, straight to the search.
    await press('Share another address');
    expect(app.getPathname()).toBe('/setup/location');
    expect(screen.getByText('Which address?')).toBeOnTheScreen();
    // Those are for the user's own places.
    expect(screen.queryByText(i18n.t('custom.notListed'))).toBeNull();
    expect(screen.queryByText(i18n.t('setup.manualLink'))).toBeNull();

    await search('village');
    await press('Village');
    expect(app.getPathname()).toBe('/setup/street');
    await press('Lauko g.');
    expect(app.getPathname()).toBe('/setup/choose/packaging');
    await press('Second');

    expect(app.getPathname()).toBe('/share/found');
    expect(screen.getByText('Village, Lauko g.')).toBeOnTheScreen();
    expect(screen.getByText('2 pickup days, until January 9')).toBeOnTheScreen();
    await press('Share the calendar');

    expect(app.getPathname()).toBe('/share/reminders');
    // The user's own reminders aren't this address's.
    expect(screen.queryByText('My reminders')).toBeNull();
    const ics = await share();
    expect(triggers(ics)).toEqual(['TRIGGER:-PT17H']);
    expect(ics.match(/DTSTART;VALUE=DATE:.*/g)).toEqual(['DTSTART;VALUE=DATE:20270107', 'DTSTART;VALUE=DATE:20270109']);
    expect(ics).toContain('SUMMARY:Village: Mixed waste');

    await press('None');
    expect(await share()).not.toContain('VALARM');
    expect(settingsBefore()).toEqual(before);
  });

  it('can be added to the places instead, once', async () => {
    const app = await open();
    await press('Share another address');
    await search('town');
    await press('Town');
    await press('Add to my places');
    expect(app.getPathname()).toBe('/setup/done');
    const { place, otherPlaces } = useSettings.getState();
    expect(place).toEqual({ locationId: 'town', street: undefined, choices: {} });
    expect(otherPlaces).toEqual([{ id: 'home', name: undefined, place: { choices: {}, custom } }]);

    await act(async () => router.back());
    expect(app.getPathname()).toBe('/share/found');
    expect(screen.queryByText('Add to my places')).toBeNull();
    expect(screen.getByText('Share the calendar')).toBeOnTheScreen();
  });

  it('starts afresh after a search left halfway, and leaves setup of the own place alone', async () => {
    const app = await open();
    await press('Share another address');
    await search('village');
    await press('Village');
    await act(async () => router.dismissAll());
    expect(useSettings.getState().place).toEqual({ choices: {}, custom });

    await act(async () => router.navigate('/setup/location'));
    expect(screen.getByText(i18n.t('setup.locationTitle'))).toBeOnTheScreen();
    await search('town');
    await press('Town');
    expect(app.getPathname()).toBe('/setup/done');
    expect(useSettings.getState().place).toMatchObject({ locationId: 'town', custom });
  });

  it('can be the one the user is at', async () => {
    mockLocateHome.mockResolvedValue({ ok: true, address: { locationId: 'town', streetLabel: '', number: '5' }, street: 'ok' });
    const app = await open();
    await press('Share another address');
    await press(i18n.t('setup.useLocation'));
    expect(await screen.findByText('Is this the address?')).toBeOnTheScreen();
    await press('Yes, this one');
    expect(app.getPathname()).toBe('/share/found');
    expect(useSettings.getState().place).toEqual({ choices: {}, custom });
  });

  it('in Kauno r. has its schedules only while it is shared, until it is added', async () => {
    const index = {
      schemaVersion: 1,
      generatedAt: '2027-01-01T00:00:00Z',
      areas: [{ id: 'k', kind: 'household', rule: 'kas 14 dienų', dates: ['2027-01-06', '2027-01-20'] }],
      elderships: [{ id: 'ringaudu', name: 'Ringaudų sen.', towns: ['Ringaudų k.'] }],
    };
    const addresses = { schemaVersion: 1, eldership: 'ringaudu', towns: { 'Ringaudų k.': { 'Ganyklų g.': { '2': [0] }, 'Sodų g.': { '1': [0] } } } };
    globalThis.fetch = jest.fn(async (url: string) => ({
      ok: true,
      status: 200,
      json: async () => (String(url).endsWith('kauno-r/schedule.json') ? index : addresses),
      headers: { get: (): null => null },
    })) as unknown as typeof fetch;

    const app = await open();
    await press('Share another address');
    await search('Ringaud');
    await press('Ringaudų k.');
    expect(app.getPathname()).toBe('/setup/address');
    await press('Ganyklų g.');
    await press('2');
    expect(app.getPathname()).toBe('/share/found');
    expect(screen.getByText('Ganyklų g. 2, Ringaudų k.')).toBeOnTheScreen();
    expect(personalsOf(useSchedule.getState().data)).toEqual([]);

    await press('Share the calendar');
    const ics = await share();
    expect(ics.match(/DTSTART;VALUE=DATE:.*/g)).toEqual(['DTSTART;VALUE=DATE:20270106', 'DTSTART;VALUE=DATE:20270120']);
    expect(File).toHaveBeenLastCalledWith('cache', 'siuksliaveze-ganyklu-g-2.ics');

    await act(async () => router.back());
    await press('Add to my places');
    expect(personalsOf(useSchedule.getState().data)).toHaveLength(1);
    expect(useSettings.getState().place?.kauno).toMatchObject({ street: 'Ganyklų g.', house: '2' });
  });

  it('goes back to the share screen when there is none, e.g. after the app was restarted', async () => {
    const app = await renderRouter(routes, { initialUrl: '/share/reminders' });
    expect(app.getPathname()).toBe('/share');
  });
});
