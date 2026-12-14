/**
 * The sorting guide at a TRATC town street that no food waste route names (lib/guide.ts
 * SHARED_KINDS): the street may have a food waste container that apartment buildings share, so
 * food waste goes there, or without one to compost or mixed waste; never "not collected". A street
 * a route names has its bin, and a place without any food waste row has none.
 */
import Guide from '@/app/guide';
import i18n from '@/i18n';
import { displayName, guideItem, guideLanguage } from '@/lib/guide';
import type { Place } from '@/lib/resolve';
import type { ScheduleData } from '@/lib/schedule';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const LANGUAGES = ['en', 'lt', 'pl', 'ru'];

const data: ScheduleData = {
  schemaVersion: 1,
  generatedAt: new Date().toISOString(),
  source: '',
  coverage: {},
  areas: [
    { id: 'th', kind: 'household', name: 'Telšių miesto', dates: ['2099-01-01'], provider: 'telsiai' },
    { id: 'tf', kind: 'food', name: 'Telšių m.: Aguonų g.', dates: ['2099-01-01'], provider: 'telsiai' },
  ],
  locations: [
    {
      id: 'telsiai-m',
      name: 'Telšiai',
      type: 'm.',
      district: 'Telšių miesto',
      provider: 'telsiai',
      streets: [
        ['s-route', 'Aguonų g.'],
        ['s-none', 'Telšių g.'],
      ],
      schedule: { household: { area: 'th' }, food: { streets: { 's-route': ['tf'], 's-none': [] } } },
    },
    { id: 'degaiciai', name: 'Degaičiai', type: 'k.', district: 'Degaičių', provider: 'telsiai', schedule: { household: { area: 'th' } } },
  ],
};

const routes = { _layout: () => <Stack screenOptions={{ headerShown: false }} />, guide: Guide };

/** Opens the guide at the place and the advice for fruit and vegetable peels (a popular item). */
async function peels(place: Place, language: string) {
  await i18n.changeLanguage(language);
  useSchedule.setState({ data, error: null, refreshing: false, lastChecked: new Date().toISOString(), changes: [] });
  useSettings.setState({ onboarded: true, place, placeId: 'home', otherPlaces: [] });
  await renderRouter(routes, { initialUrl: '/guide' });
  const name = displayName(guideItem('peels')!, guideLanguage(language));
  const row = await screen.findByText(name);
  await act(async () => fireEvent.press(row));
}

const food = () => i18n.t('kinds.food');

afterAll(async () => {
  await i18n.changeLanguage('en');
});

it.each(LANGUAGES)("tells what to do without a container on a street no food route names, not \"not collected\" (%s)", async (language) => {
  await peels({ locationId: 'telsiai-m', street: 's-none', choices: {} }, language);
  expect(await screen.findByText(i18n.t('guide.withoutContainer', { kind: food() }))).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('guide.notCollected', { kind: food() }))).toBeNull();
});

it('gives the food waste bin on a street a route names', async () => {
  await peels({ locationId: 'telsiai-m', street: 's-route', choices: {} }, 'en');
  expect(screen.queryByText(i18n.t('guide.withoutContainer', { kind: food() }))).toBeNull();
  expect(screen.queryByText(i18n.t('guide.notCollected', { kind: food() }))).toBeNull();
});

it.each([
  ['a place without a food waste row', { locationId: 'degaiciai', choices: {} }],
  ['the user saying they have no food waste container', { locationId: 'telsiai-m', street: 's-none', choices: { food: null } }],
] as [string, Place][])('says "not collected" for %s', async (_, place) => {
  await peels(place, 'en');
  expect(await screen.findByText(i18n.t('guide.notCollected', { kind: food() }))).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('guide.withoutContainer', { kind: food() }))).toBeNull();
});
