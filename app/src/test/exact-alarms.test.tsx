/**
 * "Alarms & reminders" (Android 12+): the Settings row that says whether reminders come on time
 * and opens the phone's page, and home's one-time notice asking for it.
 */
import Home from '@/app/index';
import Settings from '@/app/settings';
import i18n, { type Language } from '@/i18n';
import { allowExactAlarms, exactAlarmState, hasNotificationPermission } from '@/lib/notifications';
import type { ScheduleData } from '@/lib/schedule';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import { AppState, type AppStateStatus, Linking } from 'react-native';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/notifications', () => ({
  TEST_REMINDER_WITHIN_MINUTES: 4,
  scheduleTestReminder: jest.fn(),
  exactAlarmState: jest.fn(),
  allowExactAlarms: jest.fn(),
  hasNotificationPermission: jest.fn(async () => true),
  requestNotificationPermission: jest.fn(async () => true),
  notifyScheduleChanges: jest.fn(async () => undefined),
}));
jest.mock('@expo/ui/community/datetime-picker', () => ({ DateTimePicker: () => null }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));

const state = jest.mocked(exactAlarmState);
const allow = jest.mocked(allowExactAlarms);
const notificationsOn = jest.mocked(hasNotificationPermission);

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

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  jest.clearAllMocks();
  state.mockResolvedValue('off');
  allow.mockResolvedValue(true);
  notificationsOn.mockResolvedValue(true);
  globalThis.fetch = jest.fn(async () => ({ ok: false, status: 404, headers: { get: () => null } })) as unknown as typeof fetch;
  useSchedule.setState({ data, error: null, refreshing: false, lastChecked: new Date().toISOString(), changes: [] });
  useSettings.setState({
    onboarded: true,
    place: { locationId: 'riese', choices: {} },
    placeId: 'home',
    otherPlaces: [],
    reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }] },
    exactAlarmsAsked: false,
  });
});

afterEach(async () => {
  await i18n.changeLanguage('en');
});

describe('Settings', () => {
  const open = async () => {
    await renderRouter(routes, { initialUrl: '/settings' });
    // The row appears once the state is known.
    await act(async () => {});
  };

  it.each<Language>(['en', 'lt', 'pl', 'ru'])('says reminders may come late, and opens the phone page (%s)', async (lang) => {
    await i18n.changeLanguage(lang);
    await open();
    expect(screen.getByText(i18n.t('settings.exactAlarms'))).toBeOnTheScreen();
    expect(screen.getByText(i18n.t('settings.exactAlarmsOff'))).toBeOnTheScreen();

    await act(async () => fireEvent.press(screen.getByText(i18n.t('settings.exactAlarms'))));
    expect(allow).toHaveBeenCalledTimes(1);
    expect(screen.getByText(i18n.t('settings.exactAlarmsOn'))).toBeOnTheScreen();
    expect(screen.queryByText(i18n.t('settings.exactAlarmsOff'))).toBeNull();
  });

  it('stays off when the user comes back without allowing it', async () => {
    allow.mockResolvedValue(false);
    await open();
    await act(async () => fireEvent.press(screen.getByText(i18n.t('settings.exactAlarms'))));
    expect(screen.getByText(i18n.t('settings.exactAlarmsOff'))).toBeOnTheScreen();
  });

  it("opens the app's info page when the phone can't open its Alarms & reminders page", async () => {
    allow.mockRejectedValue(new Error('ERR_MISSING_ACTIVITY'));
    const openSettings = jest.spyOn(Linking, 'openSettings').mockResolvedValue(undefined);
    await open();
    await act(async () => fireEvent.press(screen.getByText(i18n.t('settings.exactAlarms'))));
    expect(openSettings).toHaveBeenCalledTimes(1);
    expect(screen.getByText(i18n.t('settings.exactAlarmsOff'))).toBeOnTheScreen();
    openSettings.mockRestore();
  });

  it('says reminders are set for the exact time when allowed, with nothing to press', async () => {
    state.mockResolvedValue('on');
    await open();
    expect(screen.getByText(i18n.t('settings.exactAlarmsOn'))).toBeOnTheScreen();
    await act(async () => fireEvent.press(screen.getByText(i18n.t('settings.exactAlarms'))));
    expect(allow).not.toHaveBeenCalled();
  });

  it('has no row where there is nothing to allow (iOS, Android before 12)', async () => {
    state.mockResolvedValue('not-needed');
    await open();
    expect(screen.getByText(i18n.t('settings.testReminder'))).toBeOnTheScreen();
    expect(screen.queryByText(i18n.t('settings.exactAlarms'))).toBeNull();
  });

  it("checks again when the app comes back, e.g. after the user changed it in the phone's settings", async () => {
    const listeners: ((next: AppStateStatus) => void)[] = [];
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_, listener) => {
      listeners.push(listener);
      return { remove: () => {} };
    });
    await open();
    expect(screen.getByText(i18n.t('settings.exactAlarmsOff'))).toBeOnTheScreen();

    state.mockResolvedValue('on');
    await act(async () => listeners.forEach((listener) => listener('active')));
    expect(screen.getByText(i18n.t('settings.exactAlarmsOn'))).toBeOnTheScreen();
  });
});

describe('Home', () => {
  const open = async () => {
    await renderRouter(routes, { initialUrl: '/' });
    expect(await screen.findByText(i18n.t('home.nextPickup'))).toBeOnTheScreen();
    await act(async () => {});
  };

  it.each<Language>(['en', 'lt', 'pl', 'ru'])('asks once, and "Not now" puts it away for good (%s)', async (lang) => {
    await i18n.changeLanguage(lang);
    await open();
    expect(screen.getByText(i18n.t('home.exactAlarmsOff'))).toBeOnTheScreen();

    await act(async () => fireEvent.press(screen.getByText(i18n.t('home.exactAlarmsLater'))));
    expect(screen.queryByText(i18n.t('home.exactAlarmsOff'))).toBeNull();
    expect(useSettings.getState().exactAlarmsAsked).toBe(true);
    expect(allow).not.toHaveBeenCalled();
  });

  it('"Allow" opens the phone page and puts the notice away', async () => {
    allow.mockResolvedValue(false);
    await open();
    await act(async () => fireEvent.press(screen.getByText(i18n.t('home.exactAlarmsAllow'))));
    expect(allow).toHaveBeenCalledTimes(1);
    // Even when the user came back without allowing it: Settings keeps the way to it.
    expect(screen.queryByText(i18n.t('home.exactAlarmsOff'))).toBeNull();
    expect(useSettings.getState().exactAlarmsAsked).toBe(true);
  });

  it('does not ask again once asked', async () => {
    useSettings.setState({ exactAlarmsAsked: true });
    await open();
    expect(screen.queryByText(i18n.t('home.exactAlarmsOff'))).toBeNull();
  });

  it.each(['on', 'not-needed'] as const)('does not ask when %s', async (value) => {
    state.mockResolvedValue(value);
    await open();
    expect(screen.queryByText(i18n.t('home.exactAlarmsOff'))).toBeNull();
  });

  it('waits until it knows whether notifications are on', async () => {
    notificationsOn.mockReturnValue(new Promise(() => {}));
    await open();
    expect(screen.queryByText(i18n.t('home.exactAlarmsOff'))).toBeNull();
    expect(screen.queryByText(i18n.t('home.notificationsOff'))).toBeNull();
  });

  it('leaves it to the notifications notice while notifications are off', async () => {
    notificationsOn.mockResolvedValue(false);
    await open();
    expect(screen.getByText(i18n.t('home.notificationsOff'))).toBeOnTheScreen();
    expect(screen.queryByText(i18n.t('home.exactAlarmsOff'))).toBeNull();
  });

  it('does not ask when no reminder is coming', async () => {
    useSettings.setState({ reminder: { times: [] } });
    await open();
    expect(screen.queryByText(i18n.t('home.exactAlarmsOff'))).toBeNull();
  });
});
