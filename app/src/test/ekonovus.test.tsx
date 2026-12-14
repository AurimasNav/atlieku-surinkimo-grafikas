/**
 * A Kauno r. address with UAB „Ekonovus“' glass and packaging schedules, and one its report has
 * no match for: what home, setup and settings show, and the user's own schedule for glass.
 */
import Home from '@/app/index';
import CustomScheduleEditor from '@/app/custom/[kind]';
import ManageKind from '@/app/kind/[kind]';
import Settings from '@/app/settings';
import SetupDone from '@/app/setup/done';
import i18n from '@/i18n';
import type { Personal, ScheduleData } from '@/lib/schedule';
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
  requestNotificationPermission: jest.fn(async () => true),
  notifyScheduleChanges: jest.fn(async () => undefined),
}));
jest.mock('@expo/ui/community/datetime-picker', () => ({ DateTimePicker: () => null }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const day = (offset: number) => {
  const date = new Date();
  date.setDate(date.getDate() + offset);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
};
const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();

const kauno = { eldership: 'ringaudu', eldershipName: 'Ringaudų sen.', town: 'Karkiškių k.', street: 'Ganyklų g.', house: '2' };
const key = 'ringaudu|Karkiškių k.|Ganyklų g.|2';
const svara = { id: 'kauno-svara', name: 'UAB „Kauno švara“', url: 'https://grafikai.svara.lt/' };
const ekonovus = { id: 'ekonovus', name: 'UAB „Ekonovus“', url: 'https://www.ekonovus.lt/aptarnavimo-grafikai/' };
const household = { id: 'kauno-household', kind: 'household' as const, name: 'kas 14 dienų', dates: [day(3)], current: true };
const glass = { id: 'kauno-glass', kind: 'glass' as const, name: 'kas 84 dienas', dates: [day(5)], current: true, companies: ['ekonovus'] };
const packaging = { id: 'kauno-packaging', kind: 'packaging' as const, name: 'kas 21 dieną', dates: [day(6)], current: true, companies: ['ekonovus'] };

const withPersonal = (personal: Personal): ScheduleData => ({
  schemaVersion: 1,
  generatedAt: new Date().toISOString(),
  source: '',
  coverage: {},
  areas: [],
  locations: [],
  personals: [personal],
});
const matched = (ekonovusBuilt = ago(0)) =>
  withPersonal({ key, areas: [household, glass, packaging], generatedAt: ago(0), providers: [svara, { ...ekonovus, generatedAt: ekonovusBuilt }] });
const notMatched = withPersonal({ key, areas: [household], generatedAt: ago(0), providers: [svara, { ...ekonovus, generatedAt: ago(0) }] });

const routes = {
  _layout: () => <Stack screenOptions={{ headerShown: false }} />,
  index: Home,
  settings: Settings,
  'setup/done': SetupDone,
  'kind/[kind]': ManageKind,
  'custom/[kind]': CustomScheduleEditor,
};
const linkText = () => i18n.t('kauno.ekonovus');

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  globalThis.fetch = jest.fn(async () => ({ ok: false, status: 404, headers: { get: () => null } })) as unknown as typeof fetch;
  useSettings.setState({ onboarded: true, place: { kauno, choices: {} }, placeId: 'home', otherPlaces: [] });
});

const show = (data: ScheduleData) =>
  useSchedule.setState({ data, error: null, refreshing: false, lastChecked: new Date().toISOString(), changes: [] });

it("shows Ekonovus' glass and packaging of a matched address without the link", async () => {
  show(matched());
  await renderRouter(routes, { initialUrl: '/' });
  expect(await screen.findByText(i18n.t('feedback.wrongDates'))).toBeOnTheScreen();
  expect(screen.getAllByText(i18n.t('kinds.glass')).length).toBeGreaterThan(0);
  expect(screen.getAllByText(i18n.t('kinds.packaging')).length).toBeGreaterThan(0);
  expect(screen.queryByText(linkText())).toBeNull();
  expect(screen.queryByText(/couldn't be checked/)).toBeNull();
});

it("names Ekonovus in the stale banner when only its part is old", async () => {
  show(matched(ago(10)));
  await renderRouter(routes, { initialUrl: '/' });
  expect(await screen.findByText(/^The schedule of UAB „Ekonovus“ couldn't be checked/)).toBeOnTheScreen();
  expect(screen.queryByText(/^The schedule of UAB „Kauno švara“/)).toBeNull();
});

it("lists both companies' official schedules in settings for a matched address", async () => {
  show(matched());
  await renderRouter(routes, { initialUrl: '/settings' });
  expect(await screen.findByText(i18n.t('settings.sourceOf', { company: 'UAB „Kauno švara“' }))).toBeOnTheScreen();
  expect(screen.getByText(i18n.t('settings.sourceOf', { company: 'UAB „Ekonovus“' }))).toBeOnTheScreen();
  expect(screen.getByText('Packaging, Glass')).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('settings.source'))).toBeNull();
  expect(screen.queryByText(`${i18n.t('kauno.glassPackaging')}: ${linkText()}`)).toBeNull();
});

it('keeps the link for an address without Ekonovus schedules, and one official schedule', async () => {
  show(notMatched);
  await renderRouter(routes, { initialUrl: '/settings' });
  expect(await screen.findByText(i18n.t('settings.source'))).toBeOnTheScreen();
  expect(screen.getByText(`${i18n.t('kauno.glassPackaging')}: ${linkText()}`)).toBeOnTheScreen();
});

it('lets an address without Ekonovus schedules set its own glass schedule, every 12 weeks', async () => {
  show(notMatched);
  const router = await renderRouter(routes, { initialUrl: '/setup/done' });
  expect(await screen.findByText(i18n.t('kauno.glassPackaging'))).toBeOnTheScreen();
  expect(screen.getByText(linkText())).toBeOnTheScreen();
  // The glass row is there, greyed out: tapping it leads to the user's own schedule.
  await act(async () => fireEvent.press(screen.getByText(i18n.t('kinds.glass'))));
  expect(router.getPathname()).toBe('/kind/glass');
  expect(screen.getByText(i18n.t('manage.statusNone'))).toBeOnTheScreen();
  await act(async () => fireEvent.press(screen.getByText(i18n.t('manage.setCustom'))));
  expect(router.getPathname()).toBe('/custom/glass');
  expect(screen.getByText(i18n.t('custom.week12'))).toBeOnTheScreen();
});
