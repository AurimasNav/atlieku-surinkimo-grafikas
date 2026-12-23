import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import i18n from '@/i18n';
import { toIsoDate } from '@/lib/dates';
import type { Area, ScheduleData } from '@/lib/schedule';
import { kaunoKey } from '@/lib/kauno';
import { refreshSchedule } from '@/lib/refresh';
import {
  allowExactAlarms,
  exactAlarmState,
  handleReminderAction,
  hasNotificationPermission,
  PLAN_SETTINGS,
  planSettingsChanged,
  scheduleTestReminder,
  syncReminders,
  TEST_REMINDER_ID,
} from '@/lib/notifications';
import { renderNextPickup } from '@/widget/render';
import { updateWidgets } from '@/widget/update';

import appConfig from '../../app.json';
import { useReminderActions, useReminderStatus } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { type SettingsState, useSettings } from '@/store/settings';

/** What the fake module has scheduled, by id: like the phone, the same id replaces a request. */
const mockScheduled = new Map<string, { identifier: string; content: { title?: string | null }; trigger: unknown }>();
let mockLastId = 0;

jest.mock('expo-notifications', () => ({
  SchedulableTriggerInputTypes: { DATE: 'date' },
  AndroidImportance: { NONE: 0, HIGH: 4 },
  IosAuthorizationStatus: { PROVISIONAL: 3 },
  getPermissionsAsync: jest.fn(async () => ({ granted: true })),
  requestPermissionsAsync: jest.fn(async () => ({ granted: true })),
  getNotificationChannelAsync: jest.fn(async () => ({ id: 'pickup-reminders', importance: 4 })),
  getAllScheduledNotificationsAsync: jest.fn(async () => [...mockScheduled.values()]),
  cancelScheduledNotificationAsync: jest.fn(async (id: string) => {
    mockScheduled.delete(id);
  }),
  cancelAllScheduledNotificationsAsync: jest.fn(async () => mockScheduled.clear()),
  scheduleNotificationAsync: jest.fn(
    async (request: { identifier?: string; content: { title?: string | null }; trigger: unknown }) => {
      const id = request.identifier ?? `scheduled-${++mockLastId}`;
      mockScheduled.set(id, { ...request, identifier: id });
      return id;
    },
  ),
  setNotificationCategoryAsync: jest.fn(async () => undefined),
  dismissNotificationAsync: jest.fn(async () => undefined),
  getExactAlarmPermissionsAsync: jest.fn(async () => ({ granted: false })),
  requestExactAlarmPermissionsAsync: jest.fn(async () => ({ granted: true })),
}));
jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));
jest.mock('@/widget/update', () => ({ updateWidgets: jest.fn(async () => undefined) }));

const mocked = jest.mocked(Notifications);

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(() => {
  jest.clearAllMocks();
  mockScheduled.clear();
  useSettings.setState({ language: 'en' });
  useReminderActions.setState({ done: [], snoozed: [], ends: [] });
});

describe('scheduleTestReminder', () => {
  it('schedules one notification two minutes ahead, on the reminders channel', async () => {
    const result = await scheduleTestReminder(new Date('2026-11-30T09:00:00'));

    // 9:02 plus Android's window for an inexact alarm (75% of the 2 minutes): 9:03:30, so 9:04.
    expect(result).toEqual({ status: 'scheduled', by: new Date('2026-11-30T09:04:00') });
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledTimes(1);
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledWith({
      identifier: TEST_REMINDER_ID,
      content: { title: 'Test reminder', body: 'The test reminder got through.', data: { type: 'test' } },
      trigger: { type: 'date', date: new Date('2026-11-30T09:02:00'), channelId: 'pickup-reminders' },
    });
  });

  it('rounds the latest arrival up to the next minute', async () => {
    // Fires at 9:02:50, may come until 9:04:20.
    const result = await scheduleTestReminder(new Date('2026-11-30T09:00:50'));
    expect(result).toEqual({ status: 'scheduled', by: new Date('2026-11-30T09:05:00') });
  });

  it('asks for the permission and schedules nothing when it is refused', async () => {
    mocked.getPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);
    mocked.requestPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);

    expect(await scheduleTestReminder()).toEqual({ status: 'off' });
    expect(mocked.requestPermissionsAsync).toHaveBeenCalled();
    expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
  });

  it('says notifications are off when only the reminders channel is switched off', async () => {
    mocked.getNotificationChannelAsync.mockResolvedValueOnce({ id: 'pickup-reminders', importance: 0 } as never);

    expect(await scheduleTestReminder()).toEqual({ status: 'off' });
    expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
  });
});

describe('syncReminders', () => {
  const kauno = { eldership: 'ringaudu', eldershipName: 'Ringaudų sen.', town: 'Karkiškių k.', street: 'Ganyklų g.', house: '2' };
  const data: ScheduleData = {
    schemaVersion: 1,
    generatedAt: '2026-11-30T04:00:00Z',
    source: '',
    coverage: {},
    areas: [],
    locations: [],
    personals: [
      {
        key: 'ringaudu|Karkiškių k.|Ganyklų g.|2',
        generatedAt: '2026-11-30T04:00:00Z',
        areas: [{ id: 'kauno-household', kind: 'household', name: 'kas 14 dienų', dates: ['2026-12-01', '2026-12-15'], current: true }],
      },
    ],
  };

  beforeEach(() => {
    useSettings.setState({
      place: { kauno, choices: {} },
      placeId: 'home',
      otherPlaces: [],
      reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }] },
    });
    useSchedule.setState({ data });
  });

  it.each([true, false])('compares only unchanged selections during refresh (edited=%s)', async (edited) => {
    const [home] = data.personals!;
    const address = edited ? { ...kauno, house: '4' } : kauno;
    const refresh = useSchedule.getState().refresh;
    useSchedule.setState({
      changes: [],
      refresh: async () => {
        if (edited) useSettings.getState().setKaunoAddress(address);
        const areas = [{ ...home.areas[0], dates: ['2026-12-01', '2026-12-16'] }];
        useSchedule.setState({ data: { ...data, personals: [{ ...home, key: kaunoKey(address), areas }] } });
        return true;
      },
    });
    try {
      await refreshSchedule(new Date('2026-11-30T09:00:00'));
      expect(useSchedule.getState().changes).toHaveLength(edited ? 0 : 1);
      expect(mocked.scheduleNotificationAsync).toHaveBeenCalledTimes(edited ? 0 : 1);
    } finally {
      useSchedule.setState({ refresh, changes: [] });
    }
  });

  it('replaces the planned reminders but keeps a pending test reminder', async () => {
    mocked.getAllScheduledNotificationsAsync.mockResolvedValueOnce([
      { identifier: 'planned-1' },
      { identifier: TEST_REMINDER_ID },
      { identifier: 'planned-2' },
    ] as never);

    const planned = await syncReminders(new Date('2026-11-30T09:00:00'));

    expect(mocked.cancelAllScheduledNotificationsAsync).not.toHaveBeenCalled();
    expect(mocked.cancelScheduledNotificationAsync.mock.calls.map(([id]) => id).sort()).toEqual(['planned-1', 'planned-2']);
    // The new plan: the evenings before 1 and 15 December (and the notice that the dates run out).
    const dates = mocked.scheduleNotificationAsync.mock.calls.map(([request]) => (request.trigger as { date: Date }).date);
    expect(dates).toEqual(expect.arrayContaining([new Date('2026-11-30T19:00:00'), new Date('2026-12-14T19:00:00')]));
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledTimes(planned);
    // A replacement is in place before we remove an old alarm.
    const firstScheduled = Math.min(...mocked.scheduleNotificationAsync.mock.invocationCallOrder);
    expect(Math.min(...mocked.cancelScheduledNotificationAsync.mock.invocationCallOrder)).toBeGreaterThan(firstScheduled);
  });

  it('keeps working reminders when scheduling fails and retries without duplicates', async () => {
    const now = new Date('2026-11-30T09:00:00');
    await syncReminders(now);
    const before = [...mockScheduled.keys()];
    useSettings.getState().setReminder({ times: [{ daysBefore: 1, hour: 18, minute: 0 }] });
    mocked.scheduleNotificationAsync.mockRejectedValueOnce(new Error('storage error'));
    await expect(syncReminders(now)).rejects.toThrow('storage error');
    expect([...mockScheduled.keys()]).toEqual(before);
    await syncReminders(now);
    await syncReminders(now);
    expect(mockScheduled.size).toBe(3);
    expect(mockScheduled.has(before[0])).toBe(false);
  });

  it.each(['stable', 'legacy'])('preserves each pickup during a partial replacement of %s alarms', async (mode) => {
    const now = new Date('2026-11-30T09:00:00');
    await syncReminders(now);
    if (mode === 'legacy') {
      const old = [...mockScheduled.values()];
      mockScheduled.clear();
      old.forEach((request, i) => {
        const identifier = `legacy-${i}`;
        mockScheduled.set(identifier, { ...request, identifier });
      });
    }
    const before = [...mockScheduled.keys()];
    useSettings.getState().setReminder({ times: [{ daysBefore: 1, hour: 18, minute: 0 }] });
    mocked.scheduleNotificationAsync
      .mockImplementationOnce(mocked.scheduleNotificationAsync.getMockImplementation()!)
      .mockRejectedValueOnce(new Error('interrupted'));
    await expect(syncReminders(now)).rejects.toThrow('interrupted');
    expect(useReminderStatus.getState()).toEqual({ failed: true, alarms: undefined });
    expect(mockScheduled.size).toBe(before.length);
    // The first pickup has its new hour. The second keeps its original alarm.
    expect(mockScheduled.has(before[0])).toBe(false);
    expect(mockScheduled.has(before[1])).toBe(true);
    await syncReminders(now);
    expect(useReminderStatus.getState().failed).toBe(false);
    expect(useReminderStatus.getState().alarms?.[0].fireAt).toEqual(new Date('2026-11-30T18:00:00'));
    expect(mockScheduled.size).toBe(3);
    expect(before.filter((id) => mockScheduled.has(id))).toEqual([]);
  });

  it('keeps a spare slot during a full-window replacement with an outstanding test', async () => {
    const now = new Date('2026-11-30T09:00:00');
    const [home] = data.personals!;
    const dates = Array.from({ length: 60 }, (_, day) => new Date(Date.UTC(2026, 11, day + 1)).toISOString().slice(0, 10));
    useSchedule.setState({ data: { ...data, personals: [{ ...home, areas: [{ ...home.areas[0], dates }] }] } });
    await scheduleTestReminder(now);
    for (let i = 0; i < 61; i++) {
      const identifier = `obsolete-${i}`;
      mockScheduled.set(identifier, { identifier, content: {}, trigger: null });
    }
    const schedule = mocked.scheduleNotificationAsync.getMockImplementation()!;
    let peak = 0;
    try {
      mocked.scheduleNotificationAsync.mockImplementation(async (request) => {
        const id = await schedule(request);
        peak = Math.max(peak, mockScheduled.size);
        return id;
      });
      expect(await syncReminders(now)).toBe(61);
      expect(peak).toBeLessThan(64);
      expect(mockScheduled.size).toBe(62);
      expect(mockScheduled.has(TEST_REMINDER_ID)).toBe(true);
    } finally {
      mocked.scheduleNotificationAsync.mockImplementation(schedule);
    }
  });

  it('restores a snooze on undo and keeps the other place marked done', async () => {
    const now = new Date('2026-11-30T19:10:00');
    const later = new Date('2026-11-30T20:00:00');
    const pickup = { place: 'home', date: '2026-12-01', kinds: ['household' as const] };
    const actions = useReminderActions.getState();
    actions.snooze('s1', later, pickup);
    actions.markDone(pickup);
    actions.markDone({ ...pickup, place: 'other' });
    await syncReminders(now);
    expect(useReminderStatus.getState().alarms?.[0].fireAt).not.toEqual(later);
    actions.undoDone(pickup);
    await syncReminders(now);
    expect(useReminderActions.getState().done).toEqual(['2026-12-01|household|other']);
    expect(useReminderStatus.getState().alarms?.[0]).toMatchObject({ pickup, fireAt: later });
  });

  it('drops a "Later" of a place removed since, and keeps the others', async () => {
    const cottage = { ...kauno, house: '4' };
    const [home] = data.personals!;
    useSchedule.setState({ data: { ...data, personals: [home, { ...home, key: kaunoKey(cottage) }] } });
    useSettings.setState({ otherPlaces: [{ id: 'cottage', place: { kauno: cottage, choices: {} } }] });
    const later = (id: string, at: string, place?: string) =>
      useReminderActions
        .getState()
        .snooze(id, new Date(at), { date: '2026-12-01', kinds: ['household'], ...(place ? { place } : {}) });
    later('home-evening', '2026-11-30T20:10:00', 'home');
    later('cottage-evening', '2026-11-30T20:20:00', 'cottage');
    // Saved before places had ids.
    later('old-evening', '2026-11-30T20:30:00');

    useSettings.getState().removePlace('cottage');
    await syncReminders(new Date('2026-11-30T19:30:00'));

    const times = [...mockScheduled.values()].map(({ trigger }) => (trigger as { date: Date }).date.getTime());
    expect(times).toEqual(
      expect.arrayContaining([new Date('2026-11-30T20:10:00').getTime(), new Date('2026-11-30T20:30:00').getTime()]),
    );
    expect(times).not.toContain(new Date('2026-11-30T20:20:00').getTime());
  });

  describe('asked for again while it runs', () => {
    const now = new Date('2026-11-30T09:00:00');
    const at = (local: string) => new Date(local).toISOString();
    const fireTime = (trigger: unknown) => (trigger as { date: Date }).date.toISOString();
    /** What is scheduled, earliest first: "<fire time> <title>", and "test" for the test reminder. */
    const scheduled = () =>
      [...mockScheduled.values()]
        .map(({ identifier, content, trigger }) =>
          identifier === TEST_REMINDER_ID ? 'test' : `${fireTime(trigger)} ${content.title}`,
        )
        .sort();
    /** The plan for the saved data: the evenings before 1 and 15 December, then the dates have run out. */
    const plan = [
      `${at('2026-11-30T19:00:00')} Tomorrow, Tuesday, December 1`,
      `${at('2026-12-14T19:00:00')} Tomorrow, Tuesday, December 15`,
      `${at('2026-12-22T19:00:00')} No pickup dates after December 15 yet`,
    ];
    const runs = () => mocked.getAllScheduledNotificationsAsync.mock.calls.length;

    it('schedules each reminder once for calls made at once, and keeps a pending test reminder', async () => {
      await scheduleTestReminder(new Date('2026-11-30T08:59:00'));

      const results = await Promise.all([syncReminders(now), syncReminders(now), syncReminders(now)]);

      expect(scheduled()).toEqual([...plan, 'test']);
      // All three were asked for before the first one read the schedule, so one run covers them.
      expect(runs()).toBe(1);
      expect(results).toEqual([3, 3, 3]);
    });

    it('waits for the running re-plan, then plans once more from the new schedule', async () => {
      const [home] = data.personals!;
      const areas = [{ ...home.areas[0], dates: ['2026-12-01', '2026-12-16'] }];
      const moved: ScheduleData = { ...data, personals: [{ ...home, areas }] };
      let second: Promise<number> | undefined;
      // A refresh brings new data while the first re-plan runs and
      // the schedule store's listener asks for a re-plan (`_layout.tsx`).
      mocked.getPermissionsAsync.mockImplementationOnce(async () => {
        useSchedule.setState({ data: moved });
        second = syncReminders(now);
        return { granted: true } as never;
      });

      expect(await syncReminders(now)).toBe(3);
      expect(await second).toBe(3);

      expect(scheduled()).toEqual([
        `${at('2026-11-30T19:00:00')} Tomorrow, Tuesday, December 1`,
        `${at('2026-12-15T19:00:00')} Tomorrow, Wednesday, December 16`,
        `${at('2026-12-24T19:00:00')} No pickup dates after December 16 yet`,
      ]);
      // The second run read the scheduled reminders only after the first had scheduled all of its own.
      expect(runs()).toBe(2);
      expect(mocked.scheduleNotificationAsync.mock.invocationCallOrder[2]).toBeLessThan(
        mocked.getAllScheduledNotificationsAsync.mock.invocationCallOrder[1],
      );
    });

    it('keeps the queue busy through the run after, so a call made during that run waits too', async () => {
      let second: Promise<number> | undefined;
      let third: Promise<number> | undefined;
      mocked.getPermissionsAsync
        .mockImplementationOnce(async () => {
          second = syncReminders(now);
          return { granted: true } as never;
        })
        .mockImplementationOnce(async () => {
          third = syncReminders(now);
          return { granted: true } as never;
        });

      expect(await syncReminders(now)).toBe(3);
      expect(await second).toBe(3);
      expect(await third).toBe(3);

      expect(scheduled()).toEqual(plan);
      expect(runs()).toBe(3);
    });

    it('plans a "Later" pressed meanwhile at the time it was pressed', async () => {
      const content = { data: { type: 'pickup', date: '2026-12-01', kinds: ['household'], place: 'home' } };
      const response = {
        actionIdentifier: 'snooze',
        notification: { request: { identifier: 'evening', content } },
      } as unknown as Notifications.NotificationResponse;
      const pressedAt = new Date('2026-11-30T19:00:30');
      let pressed: Promise<boolean> | undefined;
      // The app re-plans as it comes to the foreground just before 19:00; the 19:00 reminder goes
      // off and the user presses "Later" on it before that re-plan is done.
      mocked.getPermissionsAsync.mockImplementationOnce(async () => {
        pressed = handleReminderAction(response, pressedAt);
        return { granted: true } as never;
      });

      await syncReminders(new Date('2026-11-30T18:59:00'));
      expect(await pressed).toBe(true);

      // An hour after the press, and the reminder that went off isn't scheduled again.
      expect(scheduled()).toEqual([
        `${at('2026-11-30T20:00:30')} Tomorrow, Tuesday, December 1`,
        ...plan.slice(1),
      ]);
    });

    it('gives a call made while a re-plan reads its inputs the result of the run after it', async () => {
      let inner: Promise<number> | undefined;
      // For example a store listener that reacts to something the re-plan itself changes.
      jest.mocked(updateWidgets).mockImplementationOnce(async () => {
        inner = syncReminders(now);
      });

      expect(await syncReminders(now)).toBe(3);
      expect(await inner).toBe(3);
      expect(scheduled()).toEqual(plan);
      expect(runs()).toBe(2);
    });

    it('hands a failed re-plan over to the one asked for meanwhile, and runs the next one as usual', async () => {
      let second: Promise<number> | undefined;
      mocked.getAllScheduledNotificationsAsync.mockImplementationOnce(async () => {
        second = syncReminders(now);
        throw new Error('alarm service gone');
      });

      expect(await syncReminders(now)).toBe(3);
      expect(await second).toBe(3);
      expect(scheduled()).toEqual(plan);

      // With nothing asked for meanwhile, the caller gets the error, and the next re-plan still runs.
      mocked.getAllScheduledNotificationsAsync.mockRejectedValueOnce(new Error('alarm service gone'));
      await expect(syncReminders(now)).rejects.toThrow('alarm service gone');
      expect(await syncReminders(now)).toBe(3);
      expect(scheduled()).toEqual(plan);
    });
  });
});

/** One settlement with these rows; every type it has a row of is collected there. */
const settlement = (areas: Area[], id = 'village', name = 'Kaimas'): ScheduleData => ({
  schemaVersion: 1,
  generatedAt: '2026-12-23T04:00:00Z',
  source: '',
  coverage: {},
  areas: areas.map((area) => ({ ...area, current: true })),
  locations: [
    { id, name, type: 'k.', district: 'Kaimo', schedule: Object.fromEntries(areas.map((area) => [area.kind, { area: area.id }])) },
  ],
});
const row = (kind: Area['kind'], dates: string[], intervalDays?: number, id: string = kind): Area => ({
  id,
  kind,
  name: 'Kaimas',
  dates,
  ...(intervalDays ? { intervalDays } : {}),
});
const EVENING = { daysBefore: 1 as const, hour: 19, minute: 0 };

/** What the phone showed, as "<month>-<day> <hour>:<minute> <title> | <body>". */
let shown: string[] = [];
/** The phone's clock reaches `now`: the alarms due by then are shown, `late` hours after their time. */
const deliver = (now: Date, late = 0) => {
  for (const [id, { content, trigger }] of [...mockScheduled]) {
    const { date } = trigger as { date: Date };
    if (date.getTime() + late * 3_600_000 > now.getTime()) continue;
    mockScheduled.delete(id);
    const at = `${toIsoDate(date).slice(5)} ${date.getHours()}:${String(date.getMinutes()).padStart(2, '0')}`;
    shown.push(`${at} ${content.title} | ${(content as { body?: string }).body}`);
  }
};
/** Every 12 hours, as in the background, the app re-plans; alarms come in between. */
const live = async (from: string, to: string, late = 0) => {
  const end = new Date(to);
  for (const now = new Date(from); now <= end; now.setHours(now.getHours() + 12)) {
    deliver(now, late);
    await syncReminders(new Date(now));
  }
  deliver(end, late);
};
const isNotice = (line: string) => line.includes('No pickup dates');
const notices = () => shown.filter(isNotice);

describe('when the published dates run out', () => {
  const household = row('household', ['2026-12-02', '2026-12-16', '2026-12-30'], 14);
  const notice = (at: string, last: string, what: string) =>
    `${at} No pickup dates after ${last} yet | ${what}: no more reminders after that until a new schedule is out. Open the app to check for it.`;

  beforeEach(() => {
    shown = [];
    useSettings.setState({
      place: { locationId: 'village', choices: {} },
      placeId: 'home',
      placeName: undefined,
      otherPlaces: [],
      reminder: { times: [EVENING] },
    });
    useSchedule.setState({ data: settlement([household]) });
  });

  it('says so once, although the app re-plans after the last reminder', async () => {
    await live('2026-12-28T07:00:00', '2027-02-28T07:00:00');
    // The next pickup would be on 13 January; a week before it there is still no date.
    expect(shown).toEqual([
      '12-29 19:00 Tomorrow, Wednesday, December 30 | Mixed waste. Put your bins out by 6:00.',
      notice('01-06 19:00', 'December 30', 'Mixed waste'),
    ]);
    expect(mockScheduled.size).toBe(0);
  });

  it.each([
    ['31 December', '2026-12-31T08:00:00', '12-31 19:00'],
    ['31 December, after the reminder time', '2026-12-31T19:30:00', '01-01 19:00'],
    ['1 January', '2027-01-01T00:05:00', '01-01 19:00'],
  ])('says so the next evening when the app is updated after the last reminder, on %s', async (_, now, at) => {
    // The previous version planned nothing any more, and remembers nothing about it.
    useSchedule.setState({ data: settlement([row('household', ['2026-12-16', '2026-12-23'], 7)]) });
    await live(now, '2027-01-20T08:00:00');
    expect(shown).toEqual([notice(at, 'December 23', 'Mixed waste')]);
  });

  it('comes for the type that ends while another goes on, and later for that one', async () => {
    const glass = row('glass', ['2026-12-14', '2027-03-08'], 84);
    useSchedule.setState({ data: settlement([household, glass]) });
    await live('2026-12-28T07:00:00', '2027-06-30T07:00:00');
    expect(shown).toEqual([
      '12-29 19:00 Tomorrow, Wednesday, December 30 | Mixed waste. Put your bins out by 6:00.',
      notice('01-06 19:00', 'December 30', 'Mixed waste'),
      '03-07 19:00 Tomorrow, Monday, March 8 | Glass. Put your bins out by 6:00.',
      notice('05-24 19:00', 'March 8', 'Glass'),
    ]);
  });

  it('is one notification for the types that end together', async () => {
    useSchedule.setState({
      data: settlement([household, row('packaging', ['2026-12-07', '2026-12-28'], 21), row('glass', ['2026-11-30'])]),
    });
    await live('2026-12-28T20:00:00', '2027-06-30T08:00:00');
    expect(notices()).toEqual([notice('01-06 19:00', 'December 30', 'Mixed waste, Packaging, Glass')]);
  });

  it('is not sent when new dates arrive first, and a new end is told again', async () => {
    await live('2026-12-28T07:00:00', '2027-01-05T07:00:00');
    expect([...mockScheduled.values()].map(({ content }) => content.title)).toEqual(['No pickup dates after December 30 yet']);
    useSchedule.setState({ data: settlement([row('household', ['2026-12-30', '2027-01-13', '2027-01-27'], 14, 'h-2027')]) });
    await live('2027-01-05T19:00:00', '2027-06-30T07:00:00');
    expect(shown.map((line) => line.split(' | ')[0])).toEqual([
      '12-29 19:00 Tomorrow, Wednesday, December 30',
      '01-12 19:00 Tomorrow, Wednesday, January 13',
      '01-26 19:00 Tomorrow, Wednesday, January 27',
      '02-03 19:00 No pickup dates after January 27 yet',
    ]);
  });

  it('goes away once every type it names has new dates', async () => {
    const packaging = row('packaging', ['2026-12-30'], 14);
    useSchedule.setState({ data: settlement([household, packaging]) });
    await live('2026-12-28T07:00:00', '2027-01-07T07:00:00');
    expect(notices()).toHaveLength(1);
    const next = ['2026-12-30', '2027-01-13'];
    useSchedule.setState({ data: settlement([row('household', next, 14), packaging]) });
    await syncReminders(new Date('2027-01-07T08:00:00'));
    expect(mocked.dismissNotificationAsync).not.toHaveBeenCalled();
    useSchedule.setState({ data: settlement([row('household', next, 14), row('packaging', next, 14)]) });
    await syncReminders(new Date('2027-01-07T09:00:00'));
    expect(mocked.dismissNotificationAsync.mock.calls).toEqual([[`schedule-end-${new Date('2027-01-06T19:00:00').getTime()}`]]);
  });

  it('names the places when several are saved, in one notification', async () => {
    const cottage = settlement([row('glass', ['2026-12-28'], 14, 'cottage-glass')], 'cottage', 'Sodas');
    const data = settlement([household, row('packaging', ['2026-12-30'], 14)]);
    useSchedule.setState({
      data: { ...data, areas: [...data.areas, ...cottage.areas], locations: [...data.locations!, ...cottage.locations!] },
    });
    useSettings.setState({ otherPlaces: [{ id: 'p1', name: 'Summer house', place: { locationId: 'cottage', choices: {} } }] });
    await live('2026-12-28T07:00:00', '2027-02-28T07:00:00');
    expect(shown).toEqual([
      '12-29 19:00 Tomorrow, Wednesday, December 30 | Kaimas: Mixed waste, Packaging. Put your bins out by 6:00.',
      notice('01-04 19:00', 'December 30', 'Kaimas (Mixed waste, Packaging), Summer house (Glass)'),
    ]);
    // Another place set up later has its own ends.
    shown = [];
    useSettings.setState({ otherPlaces: [{ id: 'p2', place: { locationId: 'cottage', choices: {} } }] });
    await live('2027-02-28T08:00:00', '2027-03-31T08:00:00');
    expect(notices()).toEqual([notice('02-28 19:00', 'December 28', 'Sodas (Glass)')]);
  });

  it.each<[string, () => void]>([
    ['reminders of the type are off', () => useSettings.setState({ reminder: { times: [EVENING], kinds: { household: [] } } })],
    ["the user doesn't have the container", () => useSettings.getState().choose('household', null)],
    ['the user has an own schedule', () => useSettings.getState().setCustom('household', { start: '2026-12-30', every: 2, unit: 'week' })],
    ['the place was removed', () => useSettings.getState().removePlace('home')],
  ])('does not come when %s', async (_, change) => {
    change();
    await live('2026-12-28T07:00:00', '2027-01-31T07:00:00');
    expect(notices()).toEqual([]);
  });

  it('comes once even if the reminders of the type are turned off and on again', async () => {
    await live('2026-12-28T07:00:00', '2027-01-07T07:00:00');
    useSettings.setState({ reminder: { times: [EVENING], kinds: { household: [] } } });
    await syncReminders(new Date('2027-01-07T08:00:00'));
    useSettings.setState({ reminder: { times: [EVENING] } });
    await live('2027-01-07T09:00:00', '2027-01-31T07:00:00');
    expect(notices()).toHaveLength(1);
  });

  it('is not repeated when the data is missing for a while', async () => {
    await live('2026-12-28T07:00:00', '2027-01-07T07:00:00');
    const { data } = useSchedule.getState();
    useSchedule.setState({ data: null });
    await syncReminders(new Date('2027-01-07T08:00:00'));
    useSchedule.setState({ data });
    await live('2027-01-07T09:00:00', '2027-01-31T07:00:00');
    expect(notices()).toHaveLength(1);
  });

  // An inexact alarm, or a battery saver that holds it: the app re-plans before the phone gets to it.
  it.each([0, 1, 3, 6, 10, 14])('comes once when the phone delivers it %i hours late', async (late) => {
    for (const hour of ['07:30', '10:00', '11:30']) {
      shown = [];
      mockScheduled.clear();
      useReminderActions.setState({ ends: [] });
      await live(`2027-01-01T${hour}:00`, '2027-01-31T07:00:00', late);
      expect(notices()).toEqual([notice('01-06 19:00', 'December 30', 'Mixed waste')]);
    }
  });

  it('is planned again when the phone lost it', async () => {
    await syncReminders(new Date('2027-01-06T08:00:00'));
    // A force stop deletes the alarm, and the request stays listed.
    await syncReminders(new Date('2027-01-07T18:59:00'));
    expect([...mockScheduled.keys()]).toEqual([`schedule-end-${new Date('2027-01-06T19:00:00').getTime()}`]);
    await syncReminders(new Date('2027-01-07T19:01:00'));
    expect([...mockScheduled.keys()]).toEqual([`schedule-end-${new Date('2027-01-08T19:00:00').getTime()}`]);
    await live('2027-01-08T20:00:00', '2027-01-31T07:00:00');
    expect(notices()).toHaveLength(1);
  });

  describe('and the data no longer has a schedule of the type, without new dates for the user', () => {
    const jan13 = ['2027-01-13', '2027-01-27'];
    /** Next year's file words the rows anew: the user has to say again which one is theirs. */
    const reworded: ScheduleData = {
      ...settlement([row('household', jan13, 14, 'houses'), row('household', jan13, 14, 'flats')]),
      locations: [
        { id: 'village', name: 'Kaimas', type: 'k.', district: 'Kaimo', schedule: { household: { candidates: ['houses', 'flats'] } } },
      ],
    };

    it.each([
      ['before the notice', '2027-01-05T07:00:00'],
      ['after it', '2027-01-07T07:00:00'],
    ])('it comes once and stays until the user has dates again (%s)', async (_, until) => {
      await live('2026-12-28T07:00:00', until);
      useSchedule.setState({ data: reworded });
      await live(until, '2027-01-12T07:00:00');
      expect(notices()).toEqual([notice('01-06 19:00', 'December 30', 'Mixed waste')]);
      expect(mocked.dismissNotificationAsync).not.toHaveBeenCalled();
      useSettings.getState().choose('household', 'houses');
      await syncReminders(new Date('2027-01-12T08:00:00'));
      expect(mocked.dismissNotificationAsync).toHaveBeenCalledTimes(1);
      expect([...mockScheduled.values()].map(({ content }) => content.title)).toEqual([
        'Tomorrow, Wednesday, January 13',
        'Tomorrow, Wednesday, January 27',
        'No pickup dates after January 27 yet',
      ]);
    });

    it('it goes away when the user says they have no such container, or picks another place', async () => {
      for (const change of [
        () => useSettings.getState().choose('household', null),
        () => useSettings.getState().setLocation('elsewhere'),
      ]) {
        useSettings.setState({ place: { locationId: 'village', choices: {} } });
        useSchedule.setState({ data: settlement([household]) });
        await syncReminders(new Date('2027-01-05T07:00:00'));
        useSchedule.setState({ data: reworded });
        await syncReminders(new Date('2027-01-05T08:00:00'));
        expect(mockScheduled.size).toBe(1);
        change();
        await syncReminders(new Date('2027-01-05T09:00:00'));
        expect(mockScheduled.size).toBe(0);
      }
    });

    it('it comes for a Kauno r. container the data leaves out after its last date', async () => {
      const kauno = { eldership: 'ringaudu', eldershipName: 'Ringaudų sen.', town: 'Karkiškių k.', street: 'Ganyklų g.', house: '2' };
      const personal = (areas: Area[]): ScheduleData => ({ ...settlement([]), personals: [{ key: kaunoKey(kauno), areas }] });
      useSettings.setState({ place: { kauno, choices: {} } });
      useSchedule.setState({ data: personal([row('packaging', ['2026-12-09', '2026-12-30'])]) });
      await live('2026-12-28T07:00:00', '2026-12-30T19:00:00');
      useSchedule.setState({ data: personal([]) });
      await live('2026-12-31T07:00:00', '2027-02-28T07:00:00');
      expect(notices()).toEqual([notice('01-13 19:00', 'December 30', 'Packaging')]);
    });
  });

  it('is not repeated when the last date is corrected by a day', async () => {
    await live('2026-12-28T07:00:00', '2027-01-07T07:00:00');
    useSchedule.setState({ data: settlement([row('household', ['2026-12-16', '2026-12-31'], 14)]) });
    await live('2027-01-07T08:00:00', '2027-02-28T07:00:00');
    expect(notices()).toHaveLength(1);
    expect(mocked.dismissNotificationAsync).not.toHaveBeenCalled();
  });

  it('waits for the permission', async () => {
    await syncReminders(new Date('2027-01-05T08:00:00'));
    mocked.getPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);
    await syncReminders(new Date('2027-01-05T09:00:00'));
    expect(mockScheduled.size).toBe(0);
    expect(useReminderActions.getState().ends).toEqual([]);
    await live('2027-01-10T08:00:00', '2027-01-31T07:00:00');
    expect(notices()).toEqual([notice('01-10 19:00', 'December 30', 'Mixed waste')]);
  });

  it('is remembered across restarts of the app', async () => {
    await live('2026-12-28T07:00:00', '2027-01-07T07:00:00');
    const { partialize } = useReminderActions.persist.getOptions();
    expect(partialize?.(useReminderActions.getState())).toMatchObject({
      ends: [
        { place: 'home', where: 'village', kind: 'household', last: '2026-12-30', at: new Date('2027-01-06T19:00:00').toISOString() },
      ],
    });
  });

  it('forgets ends that no longer matter', async () => {
    await live('2026-12-28T07:00:00', '2027-01-07T07:00:00');
    useSchedule.setState({ data: settlement([row('household', ['2027-12-29'], 14)]) });
    await syncReminders(new Date('2027-01-07T08:00:00'));
    expect(useReminderActions.getState().ends.map(({ last }) => last)).toEqual(['2027-12-29']);
  });
});

describe('the text of a reminder', () => {
  const planned = async (now: string) => {
    mockScheduled.clear();
    await syncReminders(new Date(now));
    const [first] = [...mockScheduled.values()];
    return [first.content.title, (first.content as { body?: string }).body];
  };

  beforeEach(() => {
    useSettings.setState({
      place: { locationId: 'village', choices: {} },
      placeId: 'home',
      placeName: undefined,
      otherPlaces: [],
      reminder: { times: [EVENING] },
    });
    useSchedule.setState({ data: settlement([row('household', ['2027-01-01']), row('glass', ['2027-01-01'])]) });
  });

  // A phone can deliver it hours late, when "Tomorrow" alone would name the wrong day.
  it.each([
    ['en', 'Tomorrow, Friday, January 1', 'Mixed waste, Glass. Put your bins out by 6:00.'],
    ['lt', 'Rytoj, sausio 1 d., penktadienis', 'Mišrios atliekos, Stiklas. Konteinerius išstumkite iki 6:00.'],
    ['pl', 'Jutro, piątek, 1 stycznia', 'Odpady zmieszane, Szkło. Wystaw pojemniki do 6:00.'],
    ['ru', 'Завтра, пятница, 1 января', 'Смешанные отходы, Стекло. Выставьте контейнеры до 6:00.'],
  ] as const)('names the day and date (%s)', async (language, title, body) => {
    useSettings.setState({ language });
    expect(await planned('2026-12-31T08:00:00')).toEqual([title, body]);
  });

  it.each([
    ['en', 'No pickup dates after January 1 yet'],
    ['lt', 'Dar nėra išvežimo datų po sausio 1 d.'],
    ['pl', 'Nie ma jeszcze terminów odbioru po 1 stycznia'],
    ['ru', 'После 1 января дат вывоза пока нет'],
  ] as const)('names the last date when there are no more (%s)', async (language, title) => {
    useSettings.setState({ language });
    expect((await planned('2027-01-02T08:00:00'))[0]).toBe(title);
  });

  it('says "now" once the hour has come', async () => {
    const morning = (hour: number, minute: number) =>
      useSettings.setState({ reminder: { times: [{ daysBefore: 0, hour, minute }] } });
    morning(5, 59);
    expect(await planned('2026-12-31T08:00:00')).toEqual(['Today, Friday, January 1', 'Mixed waste, Glass. Put your bins out by 6:00.']);
    // Offered until this version, so many have it.
    morning(6, 0);
    expect(await planned('2026-12-31T08:00:00')).toEqual(['Today, Friday, January 1', 'Mixed waste, Glass. Put your bins out now.']);
  });
});

describe('planSettingsChanged', () => {
  const home = { eldership: 'ringaudu', eldershipName: 'Ringaudų sen.', town: 'Karkiškių k.', street: 'Ganyklų g.', house: '2' };
  const cottage = { ...home, street: 'Pievų g.', house: '7' };

  beforeEach(() => {
    useSettings.setState({
      onboarded: false,
      language: 'en',
      place: { kauno: home, choices: {} },
      placeId: 'home',
      placeName: undefined,
      otherPlaces: [{ id: 'cottage', name: 'Cottage', place: { kauno: cottage, choices: {} } }],
      reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }] },
      homeView: 'list',
      exactAlarmsAsked: false,
    });
  });

  /** Runs a setter and says whether the change it made re-plans the reminders. */
  const replans = (change: (settings: SettingsState) => void) => {
    const prev = useSettings.getState();
    change(prev);
    const state = useSettings.getState();
    // Every case changes something, so a setter that silently did nothing can't pass as "no re-plan".
    expect((Object.keys(state) as (keyof SettingsState)[]).some((key) => state[key] !== prev[key])).toBe(true);
    return planSettingsChanged(state, prev);
  };

  it.each<[string, (settings: SettingsState) => void]>([
    // The saved places that aren't shown now get reminders too, and with several places each
    // reminder names its place: before, none of these re-planned.
    ['removing a saved place other than the current one', (s) => s.removePlace('cottage')],
    ['renaming a saved place other than the current one', (s) => s.renamePlace('cottage', 'Summer house')],
    ['renaming the current place', (s) => s.renamePlace('home', 'Home')],
    [
      'moving the address of a saved place other than the current one',
      (s) => s.moveKaunoAddress(kaunoKey(cottage), { ...cottage, street: 'Pievų' }),
    ],
    [
      'moving a saved place other than the current one to a place of the schedule',
      (s) => s.moveKaunoToLocation(kaunoKey(cottage), 'kaisiadoriu-1'),
    ],
    // These re-planned before too.
    ['removing the current place', (s) => s.removePlace('home')],
    ['switching to another saved place', (s) => s.switchPlace('cottage')],
    ['adding a place', (s) => s.addPlace()],
    [
      'moving the address of the current place',
      (s) => s.moveKaunoAddress(kaunoKey(home), { ...home, street: 'Ganyklų' }),
    ],
    ['choosing a location', (s) => s.setLocation('nemencine-1')],
    ['choosing an address in Kauno r.', (s) => s.setKaunoAddress(cottage)],
    ['answering a waste type', (s) => s.choose('glass', null)],
    ['setting an own schedule', (s) => s.setCustom('green', { start: '2026-12-01', every: 2, unit: 'week' })],
    ['going back to the official schedule', (s) => s.resetKind('household')],
    ['starting a place with only own schedules', (s) => s.startCustomPlace()],
    ['changing the reminder times', (s) => s.setReminder({ times: [{ daysBefore: 0, hour: 7, minute: 0 }] })],
    ['changing the language', (s) => s.setLanguage('lt')],
  ])('re-plans after %s', (_, change) => {
    expect(replans(change)).toBe(true);
  });

  it.each<[string, (settings: SettingsState) => void]>([
    ['switching the home view', (s) => s.setHomeView('month')],
    ['finishing the welcome', (s) => s.setOnboarded()],
    ['asking about exact alarms', (s) => s.setExactAlarmsAsked()],
  ])('does not re-plan after %s', (_, change) => {
    expect(replans(change)).toBe(false);
  });

  it('lists exactly the settings a re-plan reads, and the home screen widget reads no others', async () => {
    useSchedule.setState({ data: null });
    let read = new Set<string>();
    const recorder: ProxyHandler<SettingsState> = {
      get: (target, key) => {
        read.add(String(key));
        return Reflect.get(target, key);
      },
    };
    const getState = useSettings.getState;
    const spy = jest.spyOn(useSettings, 'getState').mockImplementation(() => new Proxy(getState(), recorder));
    try {
      await syncReminders(new Date('2026-11-30T09:00:00'));
      expect([...read].sort()).toEqual([...PLAN_SETTINGS].sort());
      // Each re-plan redraws the widget (`updateWidgets`, a fake here), so it is read on its own.
      read = new Set();
      renderNextPickup(new Date('2026-11-30T09:00:00'));
      expect(read.size).toBeGreaterThan(0);
      expect([...read].filter((key) => !(PLAN_SETTINGS as readonly string[]).includes(key))).toEqual([]);
    } finally {
      spy.mockRestore();
    }
  });
});

describe('exact alarms', () => {
  /** jest-expo runs the tests as iOS; these need an Android version. */
  const onAndroid = (version: number) => {
    jest.replaceProperty(Platform, 'OS', 'android');
    jest.spyOn(Platform, 'Version', 'get').mockReturnValue(version);
  };
  const exact = (granted: boolean) => mocked.getExactAlarmPermissionsAsync.mockResolvedValue({ granted } as never);

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('detects a disabled channel without requesting permission again', async () => {
    onAndroid(34);
    mocked.getNotificationChannelAsync.mockResolvedValueOnce({ importance: 0 } as never);
    expect(await hasNotificationPermission(true)).toBe(false);
    expect(await hasNotificationPermission(true)).toBe(true);
    expect(mocked.requestPermissionsAsync).not.toHaveBeenCalled();
  });

  it('has nothing to allow on iOS or before Android 12', async () => {
    expect(await exactAlarmState()).toBe('not-needed');
    onAndroid(30);
    expect(await exactAlarmState()).toBe('not-needed');
    expect(await allowExactAlarms()).toBe(true);
    expect(mocked.getExactAlarmPermissionsAsync).not.toHaveBeenCalled();
    expect(mocked.requestExactAlarmPermissionsAsync).not.toHaveBeenCalled();
  });

  it.each([31, 34, 36])('reads "Alarms & reminders" on Android API %i', async (version) => {
    onAndroid(version);
    exact(true);
    expect(await exactAlarmState()).toBe('on');
    exact(false);
    expect(await exactAlarmState()).toBe('off');
  });

  it("opens the phone's page only while the access is off, and says what the user chose", async () => {
    onAndroid(34);
    exact(true);
    expect(await allowExactAlarms()).toBe(true);
    expect(mocked.requestExactAlarmPermissionsAsync).not.toHaveBeenCalled();

    exact(false);
    expect(await allowExactAlarms()).toBe(true);
    mocked.requestExactAlarmPermissionsAsync.mockResolvedValueOnce({ granted: false } as never);
    expect(await allowExactAlarms()).toBe(false);
    expect(mocked.requestExactAlarmPermissionsAsync).toHaveBeenCalledTimes(2);
  });

  it('declares the user-granted SCHEDULE_EXACT_ALARM, and not the Play-restricted USE_EXACT_ALARM', () => {
    // requestExactAlarmPermissionsAsync rejects without the declaration.
    const { permissions, blockedPermissions } = appConfig.expo.android;
    expect(permissions).toContain('android.permission.SCHEDULE_EXACT_ALARM');
    expect(permissions).not.toContain('android.permission.USE_EXACT_ALARM');
    expect(blockedPermissions).not.toContain('android.permission.SCHEDULE_EXACT_ALARM');
  });
});
