/**
 * "Pause app activity if unused" (Android 12+): home says once that reminders stop then, and the
 * Settings row opens the app's page in the phone's settings.
 */
import Home from '@/app/index';
import Settings from '@/app/settings';
import i18n, { type Language } from '@/i18n';
import { exactAlarmState } from '@/lib/notifications';
import type { ScheduleData } from '@/lib/schedule';
import { isPausedIfUnused } from '@/lib/unused-app';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import { AppState, type AppStateStatus, Linking, Platform } from 'react-native';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/unused-app', () => ({ ...jest.requireActual('@/lib/unused-app'), isPausedIfUnused: jest.fn() }));
jest.mock('@/lib/notifications', () => ({
  TEST_REMINDER_WITHIN_MINUTES: 4,
  exactAlarmState: jest.fn(),
  hasNotificationPermission: jest.fn(async () => true),
}));
jest.mock('@expo/ui/community/datetime-picker', () => ({ DateTimePicker: () => null }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const paused = jest.mocked(isPausedIfUnused);
const exact = jest.mocked(exactAlarmState);

const data: ScheduleData = {
  schemaVersion: 1,
  generatedAt: new Date().toISOString(),
  source: '',
  coverage: {},
  areas: [{ id: 'h1', kind: 'household', name: 'Mišrios', dates: ['2099-01-01'] }],
  locations: [{ id: 'riese', name: 'Riešė', type: 'k.', district: 'Riešės', schedule: { household: { area: 'h1' } } }],
};
const routes = {
  _layout: () => <Stack screenOptions={{ headerShown: false }} />,
  index: Home,
  settings: Settings,
};
const open = async (initialUrl: string) => {
  await renderRouter(routes, { initialUrl });
  await act(async () => {});
};

let openSettings: jest.SpyInstance;
beforeEach(async () => {
  await i18n.changeLanguage('en');
  paused.mockReturnValue(true);
  exact.mockResolvedValue('on');
  openSettings = jest.spyOn(Linking, 'openSettings').mockResolvedValue(undefined);
  jest.spyOn(Platform, 'Version', 'get').mockReturnValue(36);
  useSchedule.setState({ data, error: null, refreshing: false, lastChecked: new Date().toISOString(), changes: [] });
  useSettings.setState({
    onboarded: true,
    place: { locationId: 'riese', choices: {} },
    placeId: 'home',
    otherPlaces: [],
    reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }] },
    exactAlarmsAsked: false,
    unusedAppAsked: false,
  });
});

afterEach(async () => {
  openSettings.mockRestore();
  await i18n.changeLanguage('en');
});

describe('Home', () => {
  const notice = () => screen.queryByText(i18n.t('home.unusedApp', { switch: i18n.t('settings.unusedSwitch') }));

  it.each([
    [32, 'unusedSwitch12'],
    [33, 'unusedSwitch'],
  ] as const)('names the switch as the phone does (API %i)', async (version, name) => {
    const versions = jest.spyOn(Platform, 'Version', 'get').mockReturnValue(version);
    await open('/');
    expect(screen.getByText(i18n.t('home.unusedApp', { switch: i18n.t(`settings.${name}`) }))).toBeOnTheScreen();
    versions.mockRestore();
  });

  it.each<Language>(['en', 'lt', 'pl', 'ru'])('says it once, and "Not now" puts it away for good (%s)', async (lang) => {
    await i18n.changeLanguage(lang);
    await open('/');
    expect(notice()).toBeOnTheScreen();
    await act(async () => fireEvent.press(screen.getByText(i18n.t('home.exactAlarmsLater'))));
    expect(notice()).toBeNull();
    expect(useSettings.getState().unusedAppAsked).toBe(true);
    expect(openSettings).not.toHaveBeenCalled();
  });

  it("opens the app's page in the phone's settings", async () => {
    await open('/');
    await act(async () => fireEvent.press(screen.getByText(i18n.t('common.openSettings'))));
    expect(openSettings).toHaveBeenCalledTimes(1);
    expect(useSettings.getState().unusedAppAsked).toBe(true);
    expect(notice()).toBeNull();
  });

  it.each<[string, () => void]>([
    ["Android doesn't pause the app", () => paused.mockReturnValue(false)],
    ['it was said before', () => useSettings.setState({ unusedAppAsked: true })],
    ['the exact alarms are asked about first', () => exact.mockResolvedValue('off')],
    ['no reminder is coming', () => useSettings.setState({ reminder: { times: [] } })],
  ])('says nothing when %s', async (_, change) => {
    change();
    await open('/');
    expect(notice()).toBeNull();
  });

  it('comes after the notice about exact alarms was put away', async () => {
    exact.mockResolvedValue('off');
    await open('/');
    await act(async () => fireEvent.press(screen.getByText(i18n.t('home.exactAlarmsLater'))));
    expect(notice()).toBeOnTheScreen();
  });
});

describe('Settings', () => {
  const row = () => screen.queryByText(i18n.t('settings.unusedApp'));

  it("has none where Android doesn't pause the app", async () => {
    paused.mockReturnValue(false);
    await open('/settings');
    expect(screen.getByText(i18n.t('settings.testReminder'))).toBeOnTheScreen();
    expect(row()).toBeNull();
  });

  it('has a row that opens the page, gone once the user turned the pausing off', async () => {
    const listeners: ((next: AppStateStatus) => void)[] = [];
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_, listener) => {
      listeners.push(listener);
      return { remove: () => {} };
    });
    await open('/settings');
    expect(screen.getByText(i18n.t('settings.unusedAppHint', { switch: i18n.t('settings.unusedSwitch') }))).toBeOnTheScreen();
    await act(async () => fireEvent.press(row()!));
    expect(openSettings).toHaveBeenCalledTimes(1);
    expect(row()).toBeOnTheScreen();

    paused.mockReturnValue(false);
    await act(async () => listeners.forEach((listener) => listener('active')));
    expect(row()).toBeNull();
  });
});
