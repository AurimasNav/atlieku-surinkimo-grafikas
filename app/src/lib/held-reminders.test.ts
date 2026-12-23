/**
 * Pickup reminders the phone delivers late: without the exact alarm permission up to an hour,
 * and with a battery saver not before the next morning. The app re-plans in between.
 */
import i18n from '@/i18n';
import { useReminderActions } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { deliver, forceStop, phone, resetPhone } from '@/test/fake-phone';

import { syncReminders } from './notifications';
import type { ReminderTime } from './reminders';
import type { WasteKind } from './schedule';

// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('expo-notifications', () => require('../test/fake-phone').notifications);
jest.mock('@/widget/update', () => ({ updateWidgets: jest.fn(async () => undefined) }));
jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));

const EVENING: ReminderTime = { daysBefore: 1, hour: 19, minute: 0 };
const MORNING: ReminderTime = { daysBefore: 0, hour: 5, minute: 0 };
/** Far away, so no notice that the dates run out comes in between. */
const LAST = '2027-12-28';

const publish = (dates: Partial<Record<WasteKind, string[]>>) => {
  const kinds = Object.keys(dates) as WasteKind[];
  const schedule = Object.fromEntries(kinds.map((kind) => [kind, { area: kind }]));
  useSchedule.setState({
    data: {
      schemaVersion: 1,
      generatedAt: '',
      source: '',
      coverage: {},
      areas: kinds.map((kind) => ({ id: kind, kind, name: kind, dates: [...dates[kind]!, LAST], current: true, intervalDays: 7 })),
      locations: ['village', 'cottage'].map((id) => ({ id, name: id, type: 'k.', district: 'Kaimo', schedule })),
    },
  });
};
const remind = (...times: ReminderTime[]) => useSettings.setState({ reminder: { times } });
/** The app re-plans, in the background or because the user opened it; the phone still holds its alarms. */
const replan = (at: string) => {
  jest.setSystemTime(new Date(at));
  return syncReminders();
};
/** The phone lets go of the alarms: what it shows then, and what the app showed since the start. */
const release = (at: string) => {
  jest.setSystemTime(new Date(at));
  deliver(new Date());
  return phone.shown;
};
const pickup = (place = 'home') => ({ date: '2026-12-29', kinds: ['household' as const], place });

const TOMORROW = '12-28 19:00 Tomorrow, Tuesday, December 29 | Mixed waste. Put your bins out by 6:00.';
const TODAY = 'Today, Tuesday, December 29 | Mixed waste.';

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(async () => {
  jest.useFakeTimers({ now: new Date('2026-12-28T07:00:00'), doNotFake: ['setImmediate', 'nextTick', 'queueMicrotask'] });
  resetPhone();
  useReminderActions.setState({ done: [], snoozed: [], ends: [], lost: [] });
  useSettings.setState({
    language: 'en',
    place: { locationId: 'village', choices: {} },
    placeId: 'home',
    placeName: undefined,
    otherPlaces: [],
  });
  remind(EVENING);
  publish({ household: ['2026-12-29'] });
  await replan('2026-12-28T07:00:00');
});

afterEach(() => {
  jest.useRealTimers();
});

it.each([
  ['a minute', ['2026-12-28T19:01:00']],
  ['10 hours', ['2026-12-29T05:00:00']],
  ['a minute, 4 and 10 hours', ['2026-12-28T19:01:00', '2026-12-28T23:00:00', '2026-12-29T05:00:00']],
])('comes when the app re-plans %s after its time, before the phone shows it', async (_, times) => {
  for (const at of times) await replan(at);
  expect(phone.shown).toEqual([]);
  expect(release('2026-12-29T05:30:00')).toEqual([TOMORROW]);
  await replan('2026-12-29T07:00:00');
  expect(phone.shown).toHaveLength(1);
});

it('is shown by the app, in words that hold, once "by 6:00" has passed', async () => {
  await replan('2026-12-29T05:59:00');
  expect(phone.shown).toEqual([]);
  await replan('2026-12-29T06:00:00');
  expect(phone.shown).toEqual([`12-29 6:00 ${TODAY} Put your bins out now.`]);
  await replan('2026-12-29T07:00:00');
  expect(release('2026-12-29T09:00:00')).toHaveLength(1);
});

it.each([
  ['06:29', 1],
  ['06:30', 0],
])('is over at 6:30 on the pickup day (%s)', async (time, count) => {
  await replan(`2026-12-29T${time}:00`);
  expect(release('2026-12-29T14:00:00')).toHaveLength(count);
});

it.each([
  [6, 30, '11:59', 1],
  [6, 30, '12:00', 0],
  [8, 0, '11:59', 1],
  [8, 0, '12:00', 0],
])('set for %i:%i that morning, it is over at noon (%s)', async (hour, minute, time, count) => {
  remind({ daysBefore: 0, hour, minute });
  await replan('2026-12-28T08:00:00');
  await replan(`2026-12-29T${time}:00`);
  expect(release('2026-12-29T14:00:00')).toHaveLength(count);
});

it('set for the afternoon of the pickup day, it is over with the day', async () => {
  remind({ daysBefore: 0, hour: 13, minute: 0 });
  await replan('2026-12-28T08:00:00');
  await replan('2026-12-29T15:00:00');
  expect([...phone.scheduled.keys()]).toContain(`pickup-home-2026-12-29-${new Date('2026-12-29T13:00:00').getTime()}`);
  await replan('2026-12-30T00:00:00');
  expect(release('2026-12-30T09:00:00')).toEqual([]);
});

describe('shown by the app', () => {
  const NOW = `12-29 6:10 ${TODAY} Put your bins out now.`;

  it('is not shown by the phone too while the rest is planned', async () => {
    phone.onSchedule = () => deliver(new Date());
    await replan('2026-12-29T06:10:00');
    expect(phone.shown).toEqual([NOW]);
    expect([...phone.tray.keys()]).toEqual([`pickup-home-2026-12-29-${new Date('2026-12-28T19:00:00').getTime()}`]);
  });

  it('comes once when the rest cannot be planned', async () => {
    phone.onSchedule = () => {
      throw new Error('no alarms');
    };
    for (const minute of ['10', '15', '20']) await replan(`2026-12-29T06:${minute}:00`).catch(() => {});
    expect(phone.shown).toEqual([NOW]);
  });
});

describe('when a force stop deleted its alarm', () => {
  it('the app shows it in the morning', async () => {
    forceStop();
    await replan('2026-12-28T20:00:00');
    expect(release('2026-12-29T05:30:00')).toEqual([]);
    await replan('2026-12-29T06:10:00');
    expect(phone.shown).toHaveLength(1);
  });

  it('it is not shown after another one of the pickup was', async () => {
    remind(EVENING, MORNING);
    await replan('2026-12-28T08:00:00');
    forceStop();
    await replan('2026-12-28T20:00:00');
    release('2026-12-29T05:00:00');
    await replan('2026-12-29T06:10:00');
    expect(phone.shown).toEqual([`12-29 5:00 ${TODAY} Put your bins out by 6:00.`]);
  });
});

describe('when its words changed meanwhile, the app shows it in the new ones', () => {
  const soon = TOMORROW.replace('19:00', '19:02');
  beforeEach(async () => {
    useSettings.setState({ otherPlaces: [{ id: 'p1', name: 'Cabin', place: { locationId: 'nowhere', choices: {} } }] });
    await replan('2026-12-28T08:00:00');
    await replan('2026-12-28T19:01:00');
    phone.shown = [];
  });

  it.each<[string, () => void, string]>([
    ['the place was renamed', () => useSettings.getState().renamePlace('home', 'Mum'), soon.replace('Mixed', 'Mum: Mixed')],
    ['the place is another settlement', () => useSettings.getState().setLocation('cottage'), soon.replace('Mixed', 'cottage: Mixed')],
    ['the other place was removed', () => useSettings.getState().removePlace('p1'), soon],
  ])('%s', async (_, change, expected) => {
    change();
    await replan('2026-12-28T19:02:00');
    await replan('2026-12-28T19:03:00');
    expect(release('2026-12-29T05:30:00')).toEqual([expected]);
  });
});

it('comes for each of two places, and goes only with its own', async () => {
  useSettings.setState({ otherPlaces: [{ id: 'p1', name: 'Cabin', place: { locationId: 'cottage', choices: {} } }] });
  await replan('2026-12-28T08:00:00');
  await replan('2026-12-28T19:01:00');
  useReminderActions.getState().markDone(pickup());
  await replan('2026-12-28T19:02:00');
  expect(release('2026-12-29T05:30:00')).toEqual([TOMORROW.replace('Mixed', 'Cabin: Mixed')]);
});

describe('with two places', () => {
  beforeEach(async () => {
    useSettings.setState({ otherPlaces: [{ id: 'p1', name: 'Cabin', place: { locationId: 'cottage', choices: {} } }] });
    await replan('2026-12-28T08:00:00');
  });

  it('the app shows each of them once "by 6:00" has passed', async () => {
    await replan('2026-12-29T06:10:00');
    expect(phone.shown.map((line) => line.split(' | ')[1])).toEqual([
      'village: Mixed waste. Put your bins out now.',
      'Cabin: Mixed waste. Put your bins out now.',
    ]);
  });

  it("one stays when the other's container is gone", async () => {
    await replan('2026-12-28T19:01:00');
    useSettings.getState().choose('household', null);
    await replan('2026-12-28T19:02:00');
    expect(release('2026-12-29T05:30:00')).toEqual([TOMORROW.replace('Mixed', 'Cabin: Mixed')]);
  });
});

describe('with a reminder in the evening and one in the morning', () => {
  beforeEach(async () => {
    remind(EVENING, MORNING);
    await replan('2026-12-28T08:00:00');
  });
  const morning = `12-29 5:00 ${TODAY} Put your bins out by 6:00.`;

  it('both come', async () => {
    await replan('2026-12-28T19:01:00');
    await replan('2026-12-29T05:01:00');
    expect(release('2026-12-29T05:30:00')).toEqual([TOMORROW, morning]);
  });

  it('the app shows one for both once "by 6:00" has passed', async () => {
    await replan('2026-12-29T06:20:00');
    expect(release('2026-12-29T09:00:00')).toEqual([`12-29 6:20 ${TODAY} Put your bins out now.`]);
  });

  it('the evening one still comes when its time was changed to one that has passed', async () => {
    await replan('2026-12-28T19:01:00');
    remind({ ...EVENING, hour: 18 }, MORNING);
    await replan('2026-12-28T19:02:00');
    expect(release('2026-12-29T05:30:00')).toEqual([TOMORROW, morning]);
  });

  it('the evening one goes when only it is turned off', async () => {
    await replan('2026-12-28T19:01:00');
    remind(MORNING);
    await replan('2026-12-28T19:02:00');
    expect(release('2026-12-29T05:30:00')).toEqual([morning]);
  });
});

it('one of that morning that says "now" stays for the day, and says it for the evening one too', async () => {
  remind(EVENING, { daysBefore: 0, hour: 6, minute: 30 });
  await replan('2026-12-28T08:00:00');
  await replan('2026-12-29T06:10:00');
  await replan('2026-12-29T09:00:00');
  expect(release('2026-12-29T10:00:00')).toEqual([`12-29 6:30 ${TODAY} Put your bins out now.`]);
});

it('one of that morning that says "now" is enough when the phone still holds both', async () => {
  remind(EVENING, { daysBefore: 0, hour: 6, minute: 15 });
  await replan('2026-12-28T08:00:00');
  await replan('2026-12-29T06:20:00');
  expect(release('2026-12-29T10:00:00')).toEqual([`12-29 6:15 ${TODAY} Put your bins out now.`]);
});

it.each<[string, () => void]>([
  ['"Bins are out" was pressed', () => useReminderActions.getState().markDone(pickup())],
  ['all reminders were turned off', () => remind()],
  ["the type's were", () => useSettings.setState({ reminder: { times: [EVENING], kinds: { household: [] } } })],
  ['the place was removed', () => useSettings.getState().removePlace('home')],
  ['the user has no such container', () => useSettings.getState().choose('household', null)],
  ['the pickup moved', () => publish({ household: ['2026-12-31'] })],
  ['the pickup was dropped', () => publish({ household: [] })],
  ['notifications were turned off', () => (phone.allowed = false)],
])('goes at once when %s', async (_, change) => {
  await replan('2026-12-28T19:01:00');
  change();
  await replan('2026-12-28T19:02:00');
  expect(release('2026-12-29T05:30:00')).toEqual([]);
});

describe('when the reminder time was changed meanwhile', () => {
  it('to a later one, only that one comes', async () => {
    await replan('2026-12-28T19:01:00');
    remind({ ...EVENING, hour: 21 });
    await replan('2026-12-28T19:02:00');
    expect(release('2026-12-28T21:00:00')).toEqual([TOMORROW.replace('19:00', '21:00')]);
  });

  it('to one that has passed too, the old one still comes', async () => {
    await replan('2026-12-28T19:01:00');
    remind({ ...EVENING, hour: 18 });
    await replan('2026-12-28T19:02:00');
    expect(release('2026-12-28T20:00:00')).toEqual([TOMORROW]);
  });

  it('before it was due, to one that has passed, it does not come at the old one', async () => {
    remind({ ...EVENING, hour: 18 });
    await replan('2026-12-28T18:30:00');
    expect(release('2026-12-28T20:00:00')).toEqual([]);
  });

  it('to a passed one, and to a later one for some types, the app says the rest of it', async () => {
    publish({ household: ['2026-12-29'], glass: ['2026-12-29'] });
    await replan('2026-12-28T08:00:00');
    await replan('2026-12-28T19:01:00');
    useSettings.setState({ reminder: { times: [{ ...EVENING, hour: 18 }], kinds: { glass: [{ ...EVENING, hour: 21 }] } } });
    await replan('2026-12-28T19:02:00');
    expect(phone.shown).toEqual([TOMORROW.replace('19:00', '19:02')]);
  });

  it('for some types, the app says the rest of it', async () => {
    publish({ household: ['2026-12-29'], glass: ['2026-12-29'] });
    await replan('2026-12-28T08:00:00');
    await replan('2026-12-28T19:01:00');
    useSettings.setState({ reminder: { times: [EVENING], kinds: { glass: [{ ...EVENING, hour: 21 }] } } });
    await replan('2026-12-28T19:02:00');
    expect(release('2026-12-28T21:00:00')).toEqual([
      TOMORROW.replace('19:00', '19:02'),
      TOMORROW.replace('19:00', '21:00').replace('Mixed waste', 'Glass'),
    ]);
  });
});

it('names only what is still collected when one type of it moved', async () => {
  publish({ household: ['2026-12-29'], glass: ['2026-12-29'] });
  await replan('2026-12-28T08:00:00');
  await replan('2026-12-28T19:01:00');
  publish({ household: ['2026-12-29'], glass: ['2027-01-05'] });
  await replan('2026-12-28T19:02:00');
  expect(release('2026-12-29T05:30:00')).toEqual([TOMORROW.replace('19:00', '19:02')]);
});

describe('with "Later"', () => {
  const later = (id: string, at: string) => useReminderActions.getState().snooze(id, new Date(at), pickup());

  it('the copy comes, also when the phone is late with it after midnight', async () => {
    release('2026-12-28T19:00:00');
    later('x', '2026-12-29T00:10:00');
    await replan('2026-12-28T23:10:00');
    await replan('2026-12-29T00:11:00');
    await replan('2026-12-29T05:00:00');
    expect(release('2026-12-29T05:30:00').slice(1)).toEqual([`12-29 0:10 ${TODAY} Put your bins out by 6:00.`]);
  });

  it('the late other one makes way for a copy the phone is late with too', async () => {
    remind({ ...EVENING, hour: 18 }, EVENING);
    await replan('2026-12-28T08:00:00');
    release('2026-12-28T18:00:00');
    later('x', '2026-12-28T19:55:00');
    await replan('2026-12-28T18:55:00');
    await replan('2026-12-28T20:00:00');
    expect(release('2026-12-28T20:10:00').map((line) => line.slice(0, 11))).toEqual(['12-28 18:00', '12-28 19:55']);
  });

  it('and for a copy that was shown first', async () => {
    remind({ ...EVENING, hour: 18 }, EVENING);
    await replan('2026-12-28T08:00:00');
    release('2026-12-28T18:00:00');
    later('x', '2026-12-28T19:05:00');
    await replan('2026-12-28T18:05:00');
    phone.lost.add(`pickup-home-2026-12-29-${new Date('2026-12-28T19:00:00').getTime()}`);
    release('2026-12-28T19:05:00');
    phone.lost.clear();
    await replan('2026-12-28T19:10:00');
    expect(release('2026-12-29T05:30:00').map((line) => line.slice(0, 11))).toEqual(['12-28 18:00', '12-28 19:05']);
  });

  it('but one after a copy that was shown on time still comes', async () => {
    remind({ ...EVENING, hour: 18 }, { ...EVENING, hour: 21 });
    await replan('2026-12-28T08:00:00');
    release('2026-12-28T18:00:00');
    later('x', '2026-12-28T19:05:00');
    await replan('2026-12-28T18:05:00');
    release('2026-12-28T19:05:00');
    await replan('2026-12-28T21:01:00');
    expect(release('2026-12-28T21:10:00').map((line) => line.slice(0, 11))).toEqual(['12-28 18:00', '12-28 19:05', '12-28 21:00']);
  });

  it('the app shows one for a copy and a reminder that are both late in the morning', async () => {
    remind({ ...EVENING, hour: 18 }, { ...EVENING, hour: 21 });
    await replan('2026-12-28T08:00:00');
    release('2026-12-28T18:00:00');
    later('x', '2026-12-28T19:05:00');
    await replan('2026-12-28T18:05:00');
    await replan('2026-12-29T06:10:00');
    expect(phone.shown.slice(1)).toEqual([`12-29 6:10 ${TODAY} Put your bins out now.`]);
  });

  it('the app does not show a late copy when another one is about to come', async () => {
    release('2026-12-28T19:00:00');
    later('x', '2026-12-28T20:00:00');
    await replan('2026-12-28T19:01:00');
    later('y', '2026-12-29T06:20:00');
    await replan('2026-12-29T06:10:00');
    expect(release('2026-12-29T06:20:00').slice(1)).toEqual([`12-29 6:20 ${TODAY} Put your bins out now.`]);
  });

  it('but not when the copy is of another waste type', async () => {
    publish({ household: ['2026-12-29'], glass: ['2026-12-29'] });
    await replan('2026-12-28T08:00:00');
    useReminderActions.getState().snooze('x', new Date('2026-12-28T20:00:00'), { ...pickup(), kinds: ['glass'] });
    await replan('2026-12-28T19:01:00');
    expect(phone.shown.map((line) => line.split(' | ')[1])).toEqual(['Mixed waste. Put your bins out by 6:00.']);
  });

  it('and for one that comes after midnight', async () => {
    remind({ ...EVENING, hour: 18 }, { ...EVENING, hour: 21 });
    await replan('2026-12-28T08:00:00');
    release('2026-12-28T18:00:00');
    later('x', '2026-12-29T00:30:00');
    await replan('2026-12-28T23:30:00');
    expect(release('2026-12-29T00:30:00').map((line) => line.slice(0, 11))).toEqual(['12-28 18:00', '12-29 0:30 ']);
  });

  it('a late copy stays next to a reminder that is still to come', async () => {
    remind({ ...EVENING, hour: 18 }, { ...EVENING, hour: 21 });
    await replan('2026-12-28T08:00:00');
    release('2026-12-28T18:00:00');
    later('x', '2026-12-28T19:05:00');
    await replan('2026-12-28T18:05:00');
    await replan('2026-12-28T19:06:00');
    expect(release('2026-12-28T21:00:00').map((line) => line.slice(0, 11))).toEqual(['12-28 18:00', '12-28 19:05', '12-28 21:00']);
  });

  it('a late copy goes with the reminders when they are turned off', async () => {
    release('2026-12-28T19:00:00');
    later('x', '2026-12-28T20:00:00');
    await replan('2026-12-28T19:01:00');
    remind();
    await replan('2026-12-28T20:01:00');
    expect(release('2026-12-28T21:00:00')).toHaveLength(1);
  });

  it('pressed on one of two in the evening, the late other one makes way for the copy', async () => {
    remind({ ...EVENING, hour: 18 }, EVENING);
    await replan('2026-12-28T08:00:00');
    release('2026-12-28T18:00:00');
    later('x', '2026-12-28T19:55:00');
    await replan('2026-12-28T19:10:00');
    expect(release('2026-12-28T20:00:00').map((line) => line.slice(0, 11))).toEqual(['12-28 18:00', '12-28 19:55']);
  });
});

it('one of two in the evening comes late next to the other, which is still to come', async () => {
  remind(EVENING, { ...EVENING, hour: 21 });
  await replan('2026-12-28T08:00:00');
  await replan('2026-12-28T19:10:00');
  expect(release('2026-12-28T21:00:00').map((line) => line.slice(0, 11))).toEqual(['12-28 19:00', '12-28 21:00']);
});
