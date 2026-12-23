/** What the app does when it's opened, comes back or is opened by a tap on a notification. */
import RootLayout from '@/app/_layout';
import { useReminderActions } from '@/store/reminder-actions';
import { useSettings } from '@/store/settings';
import { phone, resetPhone } from '@/test/fake-phone';
import { act, renderRouter } from 'expo-router/testing-library';
import { AppState, type AppStateStatus } from 'react-native';

// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('expo-notifications', () => require('./fake-phone').notifications);
jest.mock('expo-font', () => ({ ...jest.requireActual('expo-font'), useFonts: () => [true, null] }));
jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/lib/background', () => ({ registerBackgroundRefresh: jest.fn(async () => undefined) }));
jest.mock('@/lib/refresh', () => ({ refreshSchedule: jest.fn(async () => false) }));
// See setup-flow.test.tsx.
// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('react-native-reanimated', () => require('./reanimated-mock'));
jest.mock('@/widget/update', () => ({ updateWidgets: jest.fn(async () => undefined) }));

const usedAt = () => useReminderActions.getState().usedAt;
const tap = { notification: { request: { content: { data: { type: 'lost' } } } } };
let comeBack: () => Promise<void>;

const start = async () => {
  await renderRouter({ _layout: RootLayout, index: () => null, onboarding: () => null, 'setup/done': () => null }, { initialUrl: '/' });
  await act(async () => {});
};

beforeEach(() => {
  resetPhone();
  const listeners: ((next: AppStateStatus) => void)[] = [];
  jest.spyOn(AppState, 'addEventListener').mockImplementation((_, listener) => {
    listeners.push(listener as (next: AppStateStatus) => void);
    return { remove: () => {} };
  });
  comeBack = () => act(async () => listeners.forEach((listener) => listener('active')));
  useReminderActions.setState({ usedAt: undefined });
  useSettings.setState({
    onboarded: true,
    place: { locationId: 'a', choices: {} },
    placeId: 'home',
    otherPlaces: [{ id: 'p1', place: { locationId: 'b', choices: {} } }],
  });
});

it("remembers when it was last opened: Android's pause is counted from then", async () => {
  await start();
  expect(Date.now() - new Date(usedAt()!).getTime()).toBeLessThan(60_000);
  useReminderActions.setState({ usedAt: undefined });
  await comeBack();
  expect(usedAt()).toBeDefined();
});

it('shows the place a notification asks about, started by the tap or open already', async () => {
  // Its glass has to be chosen again.
  const dates = ['2098-12-31'];
  useReminderActions.setState({ lost: [{ place: 'p1', where: 'b', kind: 'glass', since: '2026-01-01', dates }] });
  phone.opened = tap;
  await start();
  expect(useSettings.getState().placeId).toBe('p1');

  useSettings.getState().switchPlace('home');
  await act(async () => phone.tap(tap));
  expect(useSettings.getState().placeId).toBe('p1');
});
