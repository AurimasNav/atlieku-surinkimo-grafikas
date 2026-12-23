/** Home: what the new schedule no longer tells, at the place shown and at another saved one. */
import Home from '@/app/index';
import ManageKind from '@/app/kind/[kind]';
import i18n, { type Language } from '@/i18n';
import type { LostSchedule } from '@/lib/lost-schedule';
import type { ScheduleData } from '@/lib/schedule';
import { useReminderActions } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import { Text } from 'react-native';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/notifications', () => ({
  exactAlarmState: jest.fn(async () => 'not-needed'),
  hasNotificationPermission: jest.fn(async () => true),
}));
jest.mock('@expo/ui/community/datetime-picker', () => ({ DateTimePicker: () => null }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const data: ScheduleData = {
  schemaVersion: 1,
  generatedAt: new Date().toISOString(),
  source: '',
  coverage: {},
  areas: ['h1', 'h2'].map((id) => ({ id, kind: 'household', name: id, dates: ['2099-01-01'] })),
  locations: [
    { id: 'riese', name: 'Riešė', type: 'k.', district: 'Riešės', schedule: { household: { area: 'h1' } } },
    { id: 'sodas', name: 'Sodas', type: 'k.', district: 'Riešės', schedule: { household: { candidates: ['h1', 'h2'] } } },
  ],
};
const lost = (place: string, where: string, kind: LostSchedule['kind'], dates = ['2098-12-31']): LostSchedule => ({
  place,
  where,
  kind,
  since: '2026-01-01',
  dates,
  told: kind === 'household' ? 'choose' : 'gone',
});
const routes = {
  _layout: () => <Stack screenOptions={{ headerShown: false }} />,
  index: Home,
  'kind/[kind]': ManageKind,
  'setup/choose/[kind]': () => <Text>choose</Text>,
};
const open = async () => {
  await renderRouter(routes, { initialUrl: '/' });
  await act(async () => {});
};
const press = (key: 'common.continue' | 'manage.noContainer') =>
  act(async () => fireEvent.press(screen.getByText(i18n.t(key))));

beforeEach(async () => {
  await i18n.changeLanguage('en');
  useSchedule.setState({ data, error: null, refreshing: false, lastChecked: new Date().toISOString(), changes: [] });
  useReminderActions.setState({ lost: [] });
  useSettings.setState({
    onboarded: true,
    place: { locationId: 'riese', choices: {} },
    placeId: 'home',
    placeName: undefined,
    otherPlaces: [{ id: 'p1', place: { locationId: 'sodas', choices: {} } }],
    reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }] },
  });
});

afterEach(async () => {
  await i18n.changeLanguage('en');
});

it.each<Language>(['en', 'lt', 'pl', 'ru'])('says which types are gone, until the user answers (%s)', async (lang) => {
  await i18n.changeLanguage(lang);
  useReminderActions.setState({ lost: [lost('home', 'riese', 'glass')] });
  await open();
  const text = `${i18n.t('home.kindGone', { kinds: i18n.t('kinds.glass') })} ${i18n.t('notifications.oldDates')}`;
  expect(screen.getByText(text)).toBeOnTheScreen();
  await press('common.continue');
  await press('manage.noContainer');
  expect(useSettings.getState().place?.choices).toEqual({ glass: null });
  expect(screen.queryByText(text)).toBeNull();
});

it.each<Language>(['en', 'lt', 'pl', 'ru'])('names another saved place that needs an answer, and shows it (%s)', async (lang) => {
  await i18n.changeLanguage(lang);
  useReminderActions.setState({ lost: [lost('p1', 'sodas', 'household'), lost('p1', 'sodas', 'glass')] });
  await open();
  const kinds = `${i18n.t('kinds.household')}, ${i18n.t('kinds.glass')}`;
  expect(screen.getByText(i18n.t('home.otherPlaceAsks', { place: 'Sodas', kinds }))).toBeOnTheScreen();
  await press('common.continue');
  expect(useSettings.getState().placeId).toBe('p1');
  const question = i18n.t('home.choosePending', { kind: i18n.t('kinds.household').toLowerCase() });
  expect(screen.getByText(`${question} ${i18n.t('notifications.oldDates')}`)).toBeOnTheScreen();
});

it('says each thing once: what to choose, what is gone and what the other place needs', async () => {
  useSettings.setState({
    place: { locationId: 'sodas', choices: {} },
    otherPlaces: [{ id: 'p1', name: 'Cabin', place: { locationId: 'sodas', choices: {} } }],
  });
  useReminderActions.setState({
    // Only the glass has old dates to come.
    lost: [lost('home', 'sodas', 'household', []), lost('home', 'sodas', 'glass'), lost('p1', 'sodas', 'household')],
  });
  await open();
  expect(screen.getByText('Tell us which mixed waste schedule is yours.')).toBeOnTheScreen();
  expect(screen.getByText(/these pickups for this place: Glass\. .* keep to the old dates\.$/)).toBeOnTheScreen();
  expect(screen.getByText('Cabin: the schedule changed and needs your answer (Mixed waste).')).toBeOnTheScreen();
});

it.each<[string, LostSchedule[]]>([
  ['the old dates have passed', [lost('home', 'riese', 'glass', ['2026-01-01'])]],
  ['none were known', [lost('home', 'riese', 'glass', [])]],
])('promises no reminders when %s', async (_, items) => {
  useReminderActions.setState({ lost: items });
  await open();
  expect(screen.getByText(i18n.t('home.kindGone', { kinds: 'Glass' }))).toBeOnTheScreen();
});

it('promises the old dates only for the type it asks about', async () => {
  // Both have to be chosen; only the glass has old dates to come.
  const [riese, sodas] = data.locations!;
  const glass = ['g1', 'g2'].map((id) => ({ id, kind: 'glass' as const, name: id, dates: ['2099-01-02'] }));
  const both = { ...sodas, schedule: { ...sodas.schedule, glass: { candidates: ['g1', 'g2'] } } };
  useSchedule.setState({ data: { ...data, areas: [...data.areas, ...glass], locations: [riese, both] } });
  useSettings.setState({ place: { locationId: 'sodas', choices: {} }, otherPlaces: [] });
  useReminderActions.setState({ lost: [lost('home', 'sodas', 'household', []), lost('home', 'sodas', 'glass')] });
  await open();
  expect(screen.getByText('Tell us which mixed waste schedule is yours.')).toBeOnTheScreen();
});

it('asks only for the place when all of it is gone', async () => {
  useSettings.setState({ place: { locationId: 'nowhere', choices: {} }, otherPlaces: [] });
  // Food waste has no container everywhere, so its row is gone rather than missing.
  useReminderActions.setState({ lost: [lost('home', 'nowhere', 'household'), lost('home', 'nowhere', 'food')] });
  await open();
  expect(screen.getByText(`${i18n.t('home.placeMissing')} ${i18n.t('notifications.oldDates')}`)).toBeOnTheScreen();
  expect(screen.queryByText(/no longer has these pickups/)).toBeNull();
});

it('promises the old dates of any type while the place itself is missing', async () => {
  useSettings.setState({ place: { locationId: 'nowhere', choices: {} }, otherPlaces: [] });
  useReminderActions.setState({ lost: [lost('home', 'nowhere', 'household', []), lost('home', 'nowhere', 'glass')] });
  await open();
  expect(screen.getByText(`${i18n.t('home.placeMissing')} ${i18n.t('notifications.oldDates')}`)).toBeOnTheScreen();
});

it.each<[string, () => void]>([
  ['of a type whose reminders are off', () => useSettings.setState({ reminder: { times: [] } })],
  ['at a place chosen anew since', () => useSettings.getState().setLocation('sodas', 'x')],
])('says nothing %s', async (_, change) => {
  useReminderActions.setState({ lost: [lost('home', 'riese', 'glass')] });
  change();
  await open();
  expect(screen.queryByText(/no longer has these pickups/)).toBeNull();
});
