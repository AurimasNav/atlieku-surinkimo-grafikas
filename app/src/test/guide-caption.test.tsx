/**
 * The line above the sorting guide's items, in every app language: it names the place whose
 * advice they are, also at a company without rules of a region here (the general rules with the
 * place's own containers), and says "general rules" only without a place.
 */
import Guide from '@/app/guide';
import i18n from '@/i18n';
import type { Place } from '@/lib/resolve';
import type { ScheduleData } from '@/lib/schedule';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { Stack } from 'expo-router';
import { renderRouter, screen } from 'expo-router/testing-library';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const LANGUAGES = ['en', 'lt', 'pl', 'ru'];

// A company without rules of a region here (lib/guide.ts REGIONS), as Zarasų r.'s.
const data: ScheduleData = {
  schemaVersion: 1,
  generatedAt: new Date().toISOString(),
  source: '',
  coverage: {},
  areas: [
    { id: 'zh', kind: 'household', name: 'Salakas', dates: ['2099-01-01'], provider: 'zarasai' },
    { id: 'zg', kind: 'glass', name: 'Salakas', dates: ['2099-01-01'], provider: 'zarasai' },
  ],
  locations: [
    {
      id: 'salakas',
      name: 'Salakas',
      type: 'mstl.',
      district: 'Salako',
      provider: 'zarasai',
      schedule: { household: { area: 'zh' }, glass: { area: 'zg' } },
    },
  ],
};

const routes = { _layout: () => <Stack screenOptions={{ headerShown: false }} />, guide: Guide };

async function open(place: Place | null, language: string, schedules: ScheduleData | null = data) {
  await i18n.changeLanguage(language);
  useSchedule.setState({ data: schedules, error: null, refreshing: false, lastChecked: new Date().toISOString(), changes: [] });
  useSettings.setState({ onboarded: true, place, placeId: 'home', otherPlaces: [] });
  await renderRouter(routes, { initialUrl: '/guide' });
}

afterAll(async () => {
  await i18n.changeLanguage('en');
});

it.each(LANGUAGES)('names a place of a company without rules of a region here, not "general rules" (%s)', async (language) => {
  await open({ locationId: 'salakas', choices: {} }, language);
  expect(await screen.findByText(i18n.t('guide.forPlace', { place: 'Salakas' }))).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('guide.general'))).toBeNull();
});

it.each(LANGUAGES)('says "your place" for rows picked by hand (%s)', async (language) => {
  await open({ choices: { household: 'zh' } }, language);
  expect(await screen.findByText(i18n.t('guide.forYourPlace'))).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('guide.general'))).toBeNull();
});

it.each(LANGUAGES)('gives the general rules without a place (%s)', async (language) => {
  await open(null, language);
  expect(await screen.findByText(i18n.t('guide.general'))).toBeOnTheScreen();
});

it('gives the general rules, as the advice does, before the schedules are on the phone', async () => {
  // Own schedules are there without the data, but the advice doesn't use the place's containers.
  await open({ choices: {}, custom: { household: { start: '2026-11-24', every: 2, unit: 'week' } } }, 'en', null);
  expect(await screen.findByText(i18n.t('guide.general'))).toBeOnTheScreen();
  expect(screen.queryByText(i18n.t('guide.forYourPlace'))).toBeNull();
});
