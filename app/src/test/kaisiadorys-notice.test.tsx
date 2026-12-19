/**
 * Home with an address of Kaišiadorių r. saved from the Kauno švara data that has no single place
 * in the schedules of SĮ „Kaišiadorių paslaugos“: it says so and leads back to choosing the place.
 */
import Home from '@/app/index';
import ChooseLocation from '@/app/setup/location';
import i18n from '@/i18n';
import type { ScheduleData } from '@/lib/schedule';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/notifications', () => ({
  exactAlarmState: jest.fn(async () => 'not-needed'),
  allowExactAlarms: jest.fn(async () => true),
  hasNotificationPermission: jest.fn(async () => true),
  notifyScheduleChanges: jest.fn(async () => undefined),
}));
jest.mock('@/lib/geolocate', () => ({ locateHome: jest.fn() }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const company = 'SĮ „Kaišiadorių paslaugos“';
const data: ScheduleData = {
  schemaVersion: 1,
  generatedAt: new Date().toISOString(),
  source: '',
  coverage: {},
  areas: [{ id: 'h-g', kind: 'household', name: 'Gudienos k.', dates: ['2099-01-01'], provider: 'kaisiadorys' }],
  providers: [
    {
      id: 'kaisiadorys',
      name: company,
      url: 'https://www.kaisiadoriupaslaugos.lt/kaisiadoriu-atlieku-isvezimo-grafikai/',
    },
  ],
  locations: [
    {
      id: 'g15546',
      name: 'Gudiena',
      type: 'k.',
      district: 'Kaišiadorių apylinkės',
      provider: 'kaisiadorys',
      schedule: { household: { area: 'h-g' } },
    },
  ],
};
// Kruonis k. has no schedule of the company.
const kruonis = {
  eldership: 'kruonio',
  eldershipName: 'Kruonio sen.',
  town: 'Kruonio k.',
  street: 'Vilniaus g.',
  house: '3',
};

const routes = {
  _layout: () => <Stack screenOptions={{ headerShown: false }} />,
  index: Home,
  'setup/location': ChooseLocation,
};

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  globalThis.fetch = jest.fn(async () => ({
    ok: false,
    status: 404,
    headers: { get: () => null },
  })) as unknown as typeof fetch;
  useSchedule.setState({ data, error: null, refreshing: false, lastChecked: new Date().toISOString(), changes: [] });
});

it('rolls the next pickup past midnight without a new download', async () => {
  jest.useFakeTimers();
  try {
    jest.setSystemTime(new Date('2026-12-19T23:59:30'));
    useSettings.setState({ onboarded: true, place: { locationId: 'g15546', choices: {} }, placeId: 'home', otherPlaces: [] });
    useSchedule.setState({ data: { ...data, areas: [{ ...data.areas[0], dates: ['2026-12-19', '2026-12-21'] }] } });
    await renderRouter(routes, { initialUrl: '/' });
    expect(screen.getByText(i18n.t('home.today'))).toBeOnTheScreen();
    await act(async () => { jest.advanceTimersByTime(60_000); });
    expect(screen.queryByText(i18n.t('home.inDays', { count: -1 }))).toBeNull();
    expect(screen.queryByText(i18n.t('home.today'))).toBeNull();
    expect(screen.getByText(i18n.t('home.tomorrow'))).toBeOnTheScreen();
  } finally {
    jest.useRealTimers();
  }
}, 30000);

it('asks to choose the place again, and opens the place search', async () => {
  useSettings.setState({ onboarded: true, place: { kauno: kruonis, choices: {} }, placeId: 'home', otherPlaces: [] });
  const router = await renderRouter(routes, { initialUrl: '/' });
  const text = i18n.t('home.placeNewCompany', { company, address: 'Vilniaus g. 3, Kruonio k. · Kruonio sen.' });
  expect(await screen.findByText(text)).toBeOnTheScreen();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('home.choosePlace'))));
  expect(router.getPathname()).toBe('/setup/location');
});

it('asks for another saved place too, and switches to it before the place search', async () => {
  const gudiena = {
    eldership: 'kaisiadoriu-apylinkes',
    eldershipName: 'Kaišiadorių apylinkės sen.',
    town: 'Gudienos k.',
    street: '',
    house: '1',
  };
  useSettings.setState({
    onboarded: true,
    place: { locationId: 'g15546', choices: {} },
    placeId: 'home',
    otherPlaces: [{ id: 'p2', name: 'Parents', place: { kauno: kruonis, choices: {} } }, { id: 'p3', place: { kauno: gudiena, choices: {} } }],
  });
  const router = await renderRouter(routes, { initialUrl: '/' });
  const text = i18n.t('home.placeNewCompany', { company, address: 'Parents (Vilniaus g. 3, Kruonio k. · Kruonio sen.)' });
  expect(await screen.findByText(text)).toBeOnTheScreen();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('home.choosePlace'))));
  expect(useSettings.getState().placeId).toBe('p2');
  expect(router.getPathname()).toBe('/setup/location');
});

it.each([
  [
    'moves',
    {
      eldership: 'kaisiadoriu-apylinkes',
      eldershipName: 'Kaišiadorių apylinkės sen.',
      town: 'Gudienos k.',
      street: '',
      house: '1',
    },
  ],
  [
    'is in Kauno r.',
    { eldership: 'ringaudu', eldershipName: 'Ringaudų sen.', town: 'Karkiškių k.', street: '', house: '1' },
  ],
])('says nothing for an address that %s', async (_, address) => {
  useSettings.setState({ onboarded: true, place: { kauno: address, choices: {} }, placeId: 'home', otherPlaces: [] });
  await renderRouter(routes, { initialUrl: '/' });
  expect(await screen.findByText(i18n.t('feedback.wrongDates'))).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('home.choosePlace'))).toBeNull();
});
