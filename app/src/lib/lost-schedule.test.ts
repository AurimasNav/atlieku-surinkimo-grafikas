/**
 * A newer schedule that no longer says which dates are the user's: driven through the app's own
 * refresh, as its background check runs it, on a phone that shows the alarms when they're due.
 */
import i18n from '@/i18n';
import { useReminderActions } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { deliver, phone, resetPhone } from '@/test/fake-phone';

import { kaunoKey } from './kauno';
import { showPlaceAskedAbout, syncReminders } from './notifications';
import { refreshSchedule } from './refresh';
import type { Place } from './resolve';
import type { Area, ScheduleData, WasteKind } from './schedule';

// eslint-disable-next-line @typescript-eslint/no-require-imports
jest.mock('expo-notifications', () => require('../test/fake-phone').notifications);
jest.mock('@/widget/update', () => ({ updateWidgets: jest.fn(async () => undefined) }));
const mockDisk = new Map<string, string>();
jest.mock('@/lib/storage', () => ({
  storage: {
    getItem: (key: string) => mockDisk.get(key) ?? null,
    setItem: (key: string, value: string) => void mockDisk.set(key, value),
    removeItem: (key: string) => void mockDisk.delete(key),
  },
}));

const EVENING = { daysBefore: 1 as const, hour: 19, minute: 0 };
const MONTHLY = ['2027-01-07', '2027-02-04', '2027-03-04'];
const OTHER_DAY = ['2027-01-12', '2027-02-09', '2027-03-09'];

const row = (id: string, dates: string[], kind: WasteKind = 'household'): Area => ({ id, kind, name: id, dates, current: true });
/** A settlement; a type with one row has its schedule, with several the user picks. */
const village = (rows: Area[], id = 'village', name = 'Kaimas'): Pick<ScheduleData, 'areas' | 'locations'> => {
  const kinds = [...new Set(rows.map((area) => area.kind))];
  const schedule = Object.fromEntries(
    kinds.map((kind) => {
      const ids = rows.filter((area) => area.kind === kind).map((area) => area.id);
      return [kind, ids.length > 1 ? { candidates: ids } : { area: ids[0] }];
    }),
  );
  return { areas: rows, locations: [{ id, name, type: 'k.', district: 'Kaimo', schedule }] };
};

/** What the site publishes. */
let site: ScheduleData;
const publish = (...villages: Pick<ScheduleData, 'areas' | 'locations'>[]) => {
  site = {
    schemaVersion: 1,
    generatedAt: new Date().toISOString(),
    source: '',
    coverage: {},
    areas: villages.flatMap(({ areas }) => areas),
    locations: villages.flatMap(({ locations }) => locations!),
  };
};

/** The app's background task (lib/background.ts). */
const check = async (at: string) => {
  jest.setSystemTime(new Date(at));
  deliver(new Date());
  await refreshSchedule();
  await syncReminders();
};
/** The task runs every 12 hours up to `to`. */
const live = async (to: string) => {
  for (const now = new Date(Date.now() + 43_200_000); now <= new Date(to); now.setHours(now.getHours() + 12)) {
    await check(now.toString());
  }
  jest.setSystemTime(new Date(to));
  deliver(new Date());
};
/** The app was closed: only what is on the disk is left. */
const restart = async () => {
  const saved = [...mockDisk];
  useSettings.setState(useSettings.getInitialState(), true);
  useSchedule.setState(useSchedule.getInitialState(), true);
  useReminderActions.setState(useReminderActions.getInitialState(), true);
  mockDisk.clear();
  for (const [key, value] of saved) mockDisk.set(key, value);
  for (const store of [useSettings, useSchedule, useReminderActions]) await store.persist.rehydrate();
};

const asked = () => phone.shown.filter((line) => /Choose your schedule|Check your pickup/.test(line));
/** Without the day and time. */
const text = (line: string) => line.split(' ').slice(2).join(' ');
const reminders = () => phone.shown.filter((line) => /Tomorrow/.test(line)).map((line) => line.slice(0, 5));
const planned = () => [...phone.scheduled.keys()].filter((id) => id.startsWith('pickup-')).map((id) => id.match(/\d{4}-\d\d-\d\d/)![0]);
const ends = () => [...phone.shown, ...[...phone.scheduled.values()].map(({ content }) => content.title)].filter((line) => line?.includes('No pickup dates'));
const CHOOSE = (what: string, kept = true) =>
  `Choose your schedule again | ${what}: the schedule changed, and it isn't clear which dates are yours. Open the app and choose. ${
    kept ? 'Until you answer, reminders keep to the old dates.' : "Until you answer, you won't get reminders for the new dates."
  }`;
const GONE = (what: string) =>
  `Check your pickup schedule | ${what}: the new schedule no longer has these pickups for your place. Open the app and check. Until you answer, reminders keep to the old dates.`;

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

beforeEach(async () => {
  jest.useFakeTimers({ now: new Date('2026-12-31T07:00:00'), doNotFake: ['setTimeout', 'clearTimeout', 'setImmediate', 'nextTick', 'queueMicrotask'] });
  resetPhone();
  globalThis.fetch = jest.fn(async (url: string) =>
    String(url).endsWith('atlieku-surinkimo-grafikas/schedule.json')
      ? { ok: true, status: 200, headers: { get: (): null => null }, json: async () => site }
      : { ok: false, status: 404, headers: { get: (): null => null } },
  ) as unknown as typeof fetch;
  useReminderActions.setState({ done: [], snoozed: [], ends: [], lost: [] });
  useSchedule.setState({ data: null, regions: undefined, changes: [] });
  useSettings.setState({
    onboarded: true,
    language: 'en',
    place: { locationId: 'village', choices: { household: 'houses 2026' } },
    placeId: 'home',
    placeName: undefined,
    otherPlaces: [],
    reminder: { times: [EVENING] },
  });
  // Until 31 December the phone has this year's rows, with next year's dates already on them.
  publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)]));
  await check('2026-12-31T07:00:00');
  expect(planned()).toEqual(MONTHLY);
});

afterEach(() => {
  jest.useRealTimers();
});

describe('when the new schedule words the rows differently', () => {
  it('goes on by itself with the only row that has the same coming dates', async () => {
    publish(village([row('flats 2027', OTHER_DAY), row('houses 2027', MONTHLY)]));
    await live('2027-02-01T07:00:00');
    expect(useSettings.getState().place?.choices.household).toBe('houses 2027');
    expect(asked()).toEqual([]);
    expect(reminders()).toEqual(['01-06']);
    expect(planned()).toEqual(MONTHLY.slice(1));
    expect(useSchedule.getState().changes).toEqual([]);
  });

  it.each([
    ['several rows have the same dates', [row('houses 2027', MONTHLY), row('cottages 2027', MONTHLY)]],
    ['none has', [row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]],
    ['one only starts with them', [row('houses 2027', [...MONTHLY, '2027-04-01']), row('flats 2027', OTHER_DAY)]],
  ])('asks once when %s, and keeps the reminders until the answer', async (_, rows) => {
    publish(village(rows));
    await live('2027-02-05T07:00:00');
    expect(asked()).toEqual([expect.stringMatching(/^12-31 19:00 /)]);
    expect(text(asked()[0])).toBe(CHOOSE('Mixed waste'));
    expect(reminders()).toEqual(['01-06', '02-03']);
    expect(planned()).toEqual(MONTHLY.slice(2));
    expect(phone.tray.has('schedule-lost')).toBe(true);

    // Answered later: the new row's dates, and nothing left of the old ones or the question.
    useSettings.getState().choose('household', rows[0].id);
    await syncReminders();
    expect(planned()).toEqual(rows[0].dates.filter((date) => date > '2027-02-05'));
    expect(phone.tray.has('schedule-lost')).toBe(false);
    await live('2027-02-20T07:00:00');
    expect(asked()).toHaveLength(1);
  });

  it('keeps a reminder of the old dates that the phone is late with', async () => {
    publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));
    await live('2027-01-06T07:00:00');
    jest.setSystemTime(new Date('2027-01-06T19:01:00'));
    await syncReminders();
    deliver(new Date());
    expect(reminders()).toEqual(['01-06']);
  });

  it('goes on by itself later, once one row has the same dates', async () => {
    publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));
    await live('2027-01-02T07:00:00');
    expect(asked()).toHaveLength(1);
    publish(village([row('houses 2027', MONTHLY), row('flats 2027', ['2027-01-13'])]));
    await live('2027-01-03T07:00:00');
    expect(useSettings.getState().place?.choices.household).toBe('houses 2027');
    expect(phone.tray.has('schedule-lost')).toBe(false);
    expect(planned()).toEqual(MONTHLY);
  });

  it('does so too when one of the dates has passed since', async () => {
    publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));
    await live('2027-01-10T07:00:00');
    publish(village([row('houses 2027', MONTHLY), row('flats 2027', ['2027-01-13'])]));
    await live('2027-01-11T07:00:00');
    expect(useSettings.getState().place?.choices.household).toBe('houses 2027');
    expect(planned()).toEqual(MONTHLY.slice(1));
  });

  it('does not answer for another place the user is just choosing', async () => {
    publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));
    await live('2027-01-02T07:00:00');
    // The data comes before the app has re-planned for the new place.
    useSettings.getState().setLocation('elsewhere');
    publish(village([row('north', MONTHLY), row('south', OTHER_DAY)], 'elsewhere'));
    await refreshSchedule();
    expect(useSettings.getState().place?.choices).toEqual({});
  });

  it('still tells about a pickup of another type that moved in the same refresh', async () => {
    const glass = (date: string) => row('glass', [date, '2027-01-22'], 'glass');
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY), glass('2027-01-08')]));
    await check('2026-12-31T08:00:00');
    publish(village([row('houses 2027', MONTHLY), row('flats 2027', OTHER_DAY), glass('2027-01-09')]));
    await check('2026-12-31T09:00:00');
    expect(phone.shown).toEqual(['12-31 9:00 Pickup dates changed | Glass: Fri, January 8 → Sat, January 9']);
  });

  it('asks again when the row the user then picked is lost too', async () => {
    publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));
    await live('2027-01-02T07:00:00');
    useSettings.getState().choose('household', 'houses 2027');
    publish(village([row('houses new', MONTHLY), row('flats new', ['2027-01-13'])]));
    await check('2027-01-02T08:00:00');
    expect(asked()).toHaveLength(2);
    expect(planned()).toEqual(OTHER_DAY);
  });

  it('drops the old dates when the user picks another place that asks too', async () => {
    const rows = [row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])];
    publish(village(rows), { areas: [], locations: village(rows, 'elsewhere').locations });
    await live('2027-01-02T07:00:00');
    expect(planned()).toEqual(MONTHLY);
    useSettings.getState().setLocation('elsewhere');
    await syncReminders();
    expect(planned()).toEqual([]);
  });

  it('does not take a row for the same once only the few dates left agree', async () => {
    publish(village([row('houses 2027', [...OTHER_DAY.slice(0, 2), MONTHLY[2]]), row('flats 2027', ['2027-01-13'])]));
    await live('2027-02-20T07:00:00');
    expect(useSettings.getState().place?.choices.household).toBe('houses 2026');
    expect(planned()).toEqual(MONTHLY.slice(2));
  });

  it('goes on with the row that has the same coming dates, whatever its past ones', async () => {
    publish(village([row('houses 2027', ['2026-12-10', ...MONTHLY]), row('flats 2027', OTHER_DAY)]));
    await live('2027-01-01T07:00:00');
    expect(useSettings.getState().place?.choices.household).toBe('houses 2027');
    expect(asked()).toEqual([]);
  });

  it('keeps the old dates only for the street and the address they are of', async () => {
    const rows = [row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])];
    useSettings.setState({ place: { locationId: 'village', street: 'a', choices: { household: 'houses 2026' } } });
    publish(village(rows));
    await live('2027-01-01T07:00:00');
    expect(planned()).toEqual(MONTHLY);
    useSettings.getState().setLocation('village', 'b');
    await syncReminders();
    expect(planned()).toEqual([]);
  });

  it('does not fail when a place is added during the refresh', async () => {
    publish(village([row('houses 2026', ['2027-01-08'])]));
    const running = refreshSchedule();
    useSettings.setState({ otherPlaces: [{ id: 'new', place: { locationId: 'village', choices: {} } }] });
    expect(await running).toBe(true);
    expect(useSchedule.getState().changes.map(({ placeId }) => placeId)).toEqual(expect.not.arrayContaining(['new']));
  });

  it('does not announce the dates of a place picked during the refresh as changed', async () => {
    const elsewhere = (date: string) => village([row('x', [date, '2027-01-28'])], 'elsewhere');
    publish(village([row('houses 2026', MONTHLY)]), elsewhere('2027-01-08'));
    await check('2026-12-31T08:00:00');
    publish(village([row('houses 2026', MONTHLY)]), elsewhere('2027-01-09'));
    const running = refreshSchedule();
    useSettings.getState().setLocation('elsewhere');
    await running;
    expect(useSchedule.getState().changes).toEqual([]);
  });

  it('asks about a row picked by hand from the whole list', async () => {
    useSettings.setState({ place: { choices: { household: 'houses 2026', packaging: null, glass: null } } });
    publish(village([row('houses 2027', MONTHLY), row('flats 2027', OTHER_DAY)]));
    await live('2027-01-02T07:00:00');
    expect(asked()).toHaveLength(1);
    expect(planned()).toEqual(MONTHLY);
  });
});

describe('when one schedule becomes several', () => {
  beforeEach(async () => {
    useSettings.setState({ place: { locationId: 'village', choices: {} } });
    publish(village([row('all', MONTHLY)]));
    await check('2026-12-31T08:00:00');
  });

  it('asks', async () => {
    publish(village([row('north', OTHER_DAY), row('south', ['2027-01-13'])]));
    await live('2027-01-07T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Mixed waste')]);
    expect(reminders()).toEqual(['01-06']);
  });

  it('goes on by itself with the only part that kept the dates', async () => {
    publish(village([row('north', OTHER_DAY), row('south', MONTHLY)]));
    await live('2027-01-07T07:00:00');
    expect(asked()).toEqual([]);
    expect(useSettings.getState().place?.choices).toEqual({ household: 'south' });
  });
});

describe('when the new schedule has no such waste type for the place', () => {
  it('says so once, and keeps the reminders until the user answers', async () => {
    publish(village([row('glass', ['2027-01-20'], 'glass')]));
    await live('2027-01-08T07:00:00');
    expect(asked().map(text)).toEqual([GONE('Mixed waste')]);
    expect(reminders()).toEqual(['01-06']);
    expect(planned()).toEqual(expect.arrayContaining(MONTHLY.slice(1)));
    useSettings.getState().choose('household', null);
    await syncReminders();
    expect(planned()).toEqual(['2027-01-20']);
    expect(phone.tray.has('schedule-lost')).toBe(false);
  });

  it('asks again once it is back as several rows', async () => {
    publish(village([]));
    await live('2027-01-02T07:00:00');
    expect(asked().map(text)).toEqual([GONE('Mixed waste')]);
    publish(village([row('north', OTHER_DAY), row('south', ['2027-01-13'])]));
    await live('2027-01-05T07:00:00');
    expect(asked().map(text)).toEqual([GONE('Mixed waste'), CHOOSE('Mixed waste')]);
    expect(planned()).toEqual(MONTHLY);
    // Gone and back again: the user knows.
    publish(village([]));
    await live('2027-01-06T07:00:00');
    publish(village([row('north', OTHER_DAY), row('south', ['2027-01-13'])]));
    await live('2027-01-08T07:00:00');
    expect(asked()).toHaveLength(2);
  });

  it('says nothing once its old dates have passed too, when it could not say it before', async () => {
    phone.allowed = false;
    publish(village([]));
    await live('2027-03-05T07:00:00');
    phone.allowed = true;
    await live('2027-03-10T07:00:00');
    expect(asked()).toEqual([]);
  });

  it('does not talk about new dates there are not, when only one of the types gone has old ones left', async () => {
    const glass = row('glass', ['2027-01-02', '2027-03-20'], 'glass');
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY), glass]));
    await check('2026-12-31T08:00:00');
    phone.shown = [];
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)]));
    await live('2027-03-21T07:00:00');
    expect(asked().map(text)).toEqual([GONE('Glass')]);
    // Told about the glass, whose dates have passed since, the mixed waste goes too.
    const { data } = useSchedule.getState();
    useSchedule.setState({ data: { ...data!, areas: [row('houses 2026', ['2027-04-01'])] } });
    publish(village([]));
    await live('2027-03-23T07:00:00');
    expect(text(asked()[1])).toBe(
      'Check your pickup schedule | Mixed waste, Glass: the new schedule no longer has these pickups for your place. Open the app and check.',
    );
  });

  it('asks for the place when the whole place is gone', async () => {
    publish(village([row('x', MONTHLY)], 'elsewhere'));
    await live('2027-01-02T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Mixed waste')]);
    expect(planned()).toEqual(MONTHLY);
    useSettings.getState().setLocation('elsewhere');
    await syncReminders();
    expect(useReminderActions.getState().lost).toEqual([]);
    expect(phone.tray.has('schedule-lost')).toBe(false);
  });

  it('takes it back when the data has it again', async () => {
    const before = site;
    publish(village([]));
    await live('2027-01-01T07:00:00');
    expect(phone.tray.has('schedule-lost')).toBe(true);
    site = before;
    await live('2027-01-02T07:00:00');
    expect(phone.tray.has('schedule-lost')).toBe(false);
    expect(planned()).toEqual(MONTHLY);
  });

  it('keeps those of a Kauno r. address too', async () => {
    const kauno = { eldership: 'ringaudu', eldershipName: 'Ringaudų sen.', town: 'Karkiškių k.', street: 'Ganyklų g.', house: '2' };
    const containers = (positions: number[], aliases = {}) => {
      const files: Record<string, unknown> = {
        'kauno-r/schedule.json': {
          schemaVersion: 1,
          generatedAt: '',
          areas: [
            { id: 'kh', kind: 'household', rule: 'kas 28 dienas', dates: MONTHLY },
            { id: 'kf', kind: 'food', rule: 'kas 28 dienas', dates: OTHER_DAY },
            { id: 'kg', kind: 'green', rule: 'kas 28 dienas', dates: ['2027-04-12'] },
          ],
          elderships: [{ id: 'ringaudu', name: 'Ringaudų sen.', towns: ['Karkiškių k.'] }],
        },
        'kauno-r/addresses/ringaudu.json': { eldership: 'Ringaudų sen.', towns: { 'Karkiškių k.': { 'Ganyklų g.': { '2': positions } } }, aliases },
        'schedule.json': site,
      };
      globalThis.fetch = jest.fn(async (url: string) => {
        const file = Object.keys(files).find((name) => String(url).endsWith(`atlieku-surinkimo-grafikas/${name}`));
        return { ok: Boolean(file), status: file ? 200 : 404, headers: { get: (): null => null }, json: async () => files[file!] };
      }) as unknown as typeof fetch;
    };
    useSettings.setState({ place: { kauno, choices: {} } });
    useSchedule.setState({ data: { ...site, personals: [{ key: kaunoKey(kauno), areas: [] }] } });
    containers([0, 1, 2]);
    await check('2026-12-31T08:00:00');
    expect(planned()).toHaveLength(7);
    containers([1, 2]);
    await live('2027-01-02T07:00:00');
    expect(asked().map(text)).toEqual([GONE('Mixed waste')]);
    expect(planned()).toHaveLength(7);

    // The data writes the address in another way now: the same place, whose question stands.
    const alias = { 'Karkiškės': { 'Ganyklų g.': { '2': ['ringaudu', 'Karkiškių k.', 'Ganyklų g.', '2'] } } };
    useSettings.setState({ place: { kauno: { ...kauno, town: 'Karkiškės' }, choices: {} } });
    const { data } = useSchedule.getState();
    const respell = (key: string) => key.replace('Karkiškių k.', 'Karkiškės');
    useSchedule.setState({ data: { ...data!, personals: data!.personals!.map((p) => ({ ...p, key: respell(p.key) })) } });
    const { lost } = useReminderActions.getState();
    useReminderActions.setState({ lost: lost.map((loss) => ({ ...loss, where: respell(loss.where) })) });
    containers([2], alias);
    await live('2027-01-03T07:00:00');
    expect(useSettings.getState().place?.kauno?.town).toBe('Karkiškių k.');
    expect(asked()).toHaveLength(2);
    expect(text(asked()[1])).toBe(GONE('Mixed waste, Food waste'));
    expect(planned()).toHaveLength(7);

    // Another address is another place.
    useSettings.getState().setKaunoAddress({ ...kauno, house: '4' });
    await syncReminders();
    expect(planned()).toEqual([]);
    expect(phone.tray.has('schedule-lost')).toBe(false);
  });
});

it('asks to choose when one type has to be chosen and another is gone', async () => {
  const flat = [row('houses 2026', ['2026-12-30']), row('flats 2026', ['2026-12-30'])];
  publish(village([...flat, row('glass', MONTHLY, 'glass')]));
  await check('2026-12-31T08:00:00');
  phone.shown = [];
  publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));
  await live('2027-01-02T07:00:00');
  // The mixed waste has no old dates to keep.
  expect(asked().map(text)).toEqual([CHOOSE('Mixed waste, Glass', false)]);
});

describe('with two saved places', () => {
  const cottage = (rows: Area[]) => village(rows, 'cottage', 'Sodas');

  beforeEach(async () => {
    useSettings.setState({ otherPlaces: [{ id: 'p1', name: 'Summer house', place: { locationId: 'cottage', choices: {} } }] });
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)]), cottage([row('glass', MONTHLY, 'glass')]));
    await check('2026-12-31T08:00:00');
  });
  const twoRows = [row('glass 1', OTHER_DAY, 'glass'), row('glass 2', ['2027-01-13'], 'glass')];

  it('asks about the one that is not shown, and a tap shows it', async () => {
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)]), cottage(twoRows));
    await live('2027-01-02T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Summer house (Glass)')]);
    expect(planned()).toHaveLength(6);

    // The app is started by the tap; the next start is an ordinary one.
    phone.opened = { notification: { request: { content: phone.tray.get('schedule-lost') } } };
    showPlaceAskedAbout();
    expect(useSettings.getState().placeId).toBe('p1');
    useSettings.getState().switchPlace('home');
    showPlaceAskedAbout();
    expect(useSettings.getState().placeId).toBe('home');
  });

  it('sends one notification about both', async () => {
    publish(village([row('houses 2027', ['2027-01-14']), row('flats 2027', OTHER_DAY)]), cottage(twoRows));
    await live('2027-01-02T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Kaimas (Mixed waste), Summer house (Glass)')]);
    const tap = { notification: { request: { content: phone.tray.get('schedule-lost') } } } as never;
    showPlaceAskedAbout(tap);
    expect(useSettings.getState().placeId).toBe('home');
    // Already at one of the two: a tap doesn't take the user away from it.
    useSettings.getState().switchPlace('p1');
    showPlaceAskedAbout(tap);
    expect(useSettings.getState().placeId).toBe('p1');
    useSettings.getState().switchPlace('home');
    // One answered: the other's question and reminders stay, without another notification.
    useSettings.getState().choose('household', 'houses 2027');
    showPlaceAskedAbout(tap);
    expect(useSettings.getState().placeId).toBe('p1');
    useSettings.getState().switchPlace('home');
    await live('2027-01-03T07:00:00');
    expect(phone.tray.has('schedule-lost')).toBe(true);
    expect(planned().sort()).toEqual([MONTHLY[0], '2027-01-14', ...MONTHLY.slice(1)]);
    expect(asked()).toHaveLength(1);
  });

  it('a tap after everything was answered changes nothing', async () => {
    publish(village([row('houses 2027', ['2027-01-14']), row('flats 2027', OTHER_DAY)]), cottage([row('glass', MONTHLY, 'glass')]));
    await live('2027-01-02T07:00:00');
    const tap = { notification: { request: { content: phone.tray.get('schedule-lost') } } } as never;
    useSettings.getState().choose('household', 'houses 2027');
    showPlaceAskedAbout(tap);
    expect(useSettings.getState().placeId).toBe('home');
  });

  it('names both when the second is lost later', async () => {
    const home = [row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)];
    publish(village(home), cottage(twoRows));
    await live('2027-01-02T07:00:00');
    publish(village([row('houses 2027', ['2027-01-14']), row('flats 2027', OTHER_DAY)]), cottage(twoRows));
    await live('2027-01-03T07:00:00');
    expect(asked().map(text)).toEqual([
      CHOOSE('Summer house (Glass)'),
      CHOOSE('Kaimas (Mixed waste), Summer house (Glass)'),
    ]);
  });

  it('keeps what a refresh found while the question was shown', async () => {
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)]), cottage(twoRows));
    const found = { place: 'home', where: 'village', kind: 'food' as const, since: '2026-12-31', dates: MONTHLY };
    phone.onShow = () => {
      phone.onShow = undefined;
      const { lost, setLost } = useReminderActions.getState();
      setLost([...lost, found]);
    };
    await check('2026-12-31T19:00:00');
    expect(asked()).toHaveLength(1);
    expect(useReminderActions.getState().lost).toEqual([expect.objectContaining({ kind: 'glass', told: 'choose' }), found]);
  });

  it('keeps the question of one when the other, in the same settlement, is answered', async () => {
    useSettings.setState({ otherPlaces: [{ id: 'p1', place: { locationId: 'village', choices: { household: 'flats 2026' } } }] });
    await syncReminders();
    publish(village([row('houses 2027', ['2027-01-14']), row('flats 2027', ['2027-01-15'])]));
    await live('2027-01-02T07:00:00');
    expect(useReminderActions.getState().lost.map(({ place }) => place)).toEqual(['home', 'p1']);
    useSettings.getState().choose('household', 'houses 2027');
    await syncReminders();
    expect(useReminderActions.getState().lost.map(({ place }) => place)).toEqual(['p1']);
    expect(planned().sort()).toEqual([OTHER_DAY[0], '2027-01-14', ...OTHER_DAY.slice(1)]);
  });

  it('moves the answer of the one that is not shown', async () => {
    const other = (id: string, choices: Place['choices']) => ({ id, place: { locationId: 'cottage', choices } });
    useSettings.setState({ otherPlaces: [other('p1', { food: null }), other('p2', { glass: null })] });
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)]), cottage([row('glass 1', MONTHLY, 'glass'), twoRows[1]]));
    await live('2027-01-02T07:00:00');
    expect(asked()).toEqual([]);
    expect(useSettings.getState().otherPlaces.map(({ place }) => place?.choices)).toEqual([
      { food: null, glass: 'glass 1' },
      { glass: null },
    ]);
    expect(useSettings.getState().place?.choices).toEqual({ household: 'houses 2026' });
  });
});

describe('when the app is closed in between', () => {
  const reworded = () => publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));

  it('asks once and keeps the reminders', async () => {
    reworded();
    for (const day of ['01-01', '01-02', '01-03']) {
      await restart();
      await check(`2027-${day}T07:00:00`);
    }
    expect(asked()).toHaveLength(1);
    expect(useReminderActions.getState().lost).toHaveLength(1);
    expect(planned()).toEqual(MONTHLY);
    await restart();
    useSettings.getState().choose('household', 'houses 2027');
    await syncReminders();
    expect(planned()).toEqual(OTHER_DAY);
  });

  it('asks at the next start when it was closed before it could', async () => {
    reworded();
    // The data and what was lost are saved together; the re-plan never comes.
    phone.allowed = false;
    await useSchedule.getState().refresh();
    await restart();
    expect(useReminderActions.getState().lost).toHaveLength(1);
    phone.allowed = true;
    await check('2027-01-01T07:00:00');
    expect(asked()).toHaveLength(1);
    expect(planned()).toEqual(MONTHLY);
  });

  it('asks for a place that was gone before this version of the app', async () => {
    useSettings.setState({ place: { locationId: 'gone', choices: {} } });
    await live('2027-01-02T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Mixed waste, Packaging, Glass', false)]);
  });

  it('asks nothing about a restored backup until the data is there', async () => {
    useSchedule.setState({ data: null });
    publish(village([row('x', MONTHLY)], 'elsewhere'));
    await check('2026-12-31T08:00:00');
    expect(asked()).toEqual([]);
  });

  it('asks an answer that was lost before this version of the app, without dates to keep', async () => {
    const { data } = useSchedule.getState();
    reworded();
    useSchedule.setState({ data: { ...data!, areas: site.areas, locations: site.locations } });
    await check('2027-01-01T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Mixed waste', false)]);
    await live('2027-01-05T07:00:00');
    expect(asked()).toHaveLength(1);
  });
});

describe('and the notice that the dates run out', () => {
  const ended = ['2026-12-02', '2026-12-30'];

  beforeEach(async () => {
    publish(village([row('houses 2026', ended), row('flats 2026', ended)]));
    await check('2026-12-31T08:00:00');
    // Not what this is about: the dates changed.
    phone.shown = [];
    phone.tray.clear();
  });

  it('gives way to the question when the new schedule is out before it comes', async () => {
    expect(ends()).toHaveLength(1);
    publish(village([row('houses 2027', MONTHLY), row('flats 2027', OTHER_DAY)]));
    await live('2027-02-28T07:00:00');
    expect(ends()).toEqual([]);
    expect(asked().map(text)).toEqual([CHOOSE('Mixed waste', false)]);
  });

  it('is replaced by it when it has come', async () => {
    await live('2027-01-21T07:00:00');
    expect(ends()).toHaveLength(1);
    expect(phone.tray.size).toBe(1);
    publish(village([row('houses 2027', ['2027-01-27']), row('flats 2027', ['2027-01-28'])]));
    await live('2027-01-22T07:00:00');
    expect([...phone.tray.keys()]).toEqual(['schedule-lost']);
    expect(ends()).toHaveLength(1);
  });

  it('gives way when only one of the new rows has dates', async () => {
    publish(village([row('houses 2027', []), row('flats 2027', OTHER_DAY)]));
    await live('2027-01-31T07:00:00');
    expect(useSettings.getState().place?.choices.household).toBe('houses 2026');
    expect(asked().map(text)).toEqual([CHOOSE('Mixed waste', false)]);
    expect(ends()).toEqual([]);
  });

  it('is followed by the question when the type was gone in between', async () => {
    publish(village([]));
    await live('2027-01-21T07:00:00');
    expect(asked()).toEqual([]);
    expect(ends()).toHaveLength(1);
    publish(village([row('north', ['2027-01-27']), row('south', ['2027-01-28'])]));
    await live('2027-02-28T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Mixed waste', false)]);
    expect(ends()).toHaveLength(1);
  });

  it.each<[string, Area[], Area[], string]>([
    ['another type of the place', [row('glass', ended, 'glass')], [], 'Kaimas (Glass)'],
    ['the same type of another place', [], [row('cottage', ended)], 'Summer house (Mixed waste)'],
  ])('stays when it is about %s than the question', async (_, here, there, what) => {
    const cottage = (rows: Area[]) => village(rows, 'cottage', 'Sodas');
    const home = [row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)];
    useSettings.setState({ otherPlaces: [{ id: 'p1', name: 'Summer house', place: { locationId: 'cottage', choices: {} } }] });
    publish(village([...home, ...here]), cottage(there));
    await check('2026-12-31T09:00:00');
    await live('2027-01-21T07:00:00');
    const shown = () => [...phone.tray].filter(([id]) => id.startsWith('schedule-end')).map(([, { body }]) => body);
    expect(shown()).toEqual([expect.stringContaining(what)]);
    // Those are out of the data now, and the home's mixed waste has to be chosen.
    publish(village([row('houses 2027', ['2027-02-05']), row('flats 2027', OTHER_DAY)]), cottage([]));
    await live('2027-01-22T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Kaimas (Mixed waste)')]);
    expect(shown()).toEqual([expect.stringContaining(what)]);
  });

  it('is not repeated when the place was missing from the data for a day', async () => {
    const before = site;
    await live('2027-01-21T07:00:00');
    expect(ends()).toHaveLength(1);
    publish(village([row('x', MONTHLY)], 'elsewhere'));
    await live('2027-01-22T07:00:00');
    site = before;
    await live('2027-02-28T07:00:00');
    expect(ends()).toHaveLength(1);
    expect(phone.tray.size).toBe(0);
  });

  it('gives way when the whole place is gone from the data', async () => {
    publish(village([row('x', MONTHLY)], 'elsewhere'));
    await live('2027-01-31T07:00:00');
    expect(asked().map(text)).toEqual([CHOOSE('Mixed waste', false)]);
    expect(ends()).toEqual([]);
  });

  it('is all there is when the new schedule has no dates either', async () => {
    publish(village([row('houses 2027', []), row('flats 2027', [])]));
    await live('2027-01-31T07:00:00');
    expect(asked()).toEqual([]);
    expect(ends()).toHaveLength(1);
    publish(village([row('glass', [], 'glass')]));
    await live('2027-02-28T07:00:00');
    expect(asked()).toEqual([]);
    expect(ends()).toHaveLength(1);
  });

  it('does not come for the old dates that were kept', async () => {
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY)]));
    await check('2026-12-31T09:00:00');
    publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));
    await live('2027-05-31T07:00:00');
    expect(reminders()).toEqual(['01-06', '02-03', '03-03']);
    expect(asked()).toHaveLength(1);
    expect(ends()).toEqual([]);
  });
});

describe('nothing is asked', () => {
  const reworded = () => publish(village([row('houses 2027', OTHER_DAY), row('flats 2027', ['2027-01-13'])]));

  it('about a type whose reminders are off, until they are on', async () => {
    useSettings.setState({ reminder: { times: [EVENING], kinds: { household: [] } } });
    reworded();
    await live('2027-01-02T07:00:00');
    expect(phone.shown).toEqual([]);
    useSettings.setState({ reminder: { times: [EVENING] } });
    await syncReminders();
    expect(asked()).toHaveLength(1);
  });

  it('about it together with another type either', async () => {
    publish(village([row('houses 2026', MONTHLY), row('flats 2026', OTHER_DAY), row('glass', MONTHLY, 'glass')]));
    await check('2026-12-31T08:00:00');
    useSettings.setState({ reminder: { times: [EVENING], kinds: { household: [] } } });
    reworded();
    await live('2027-01-02T07:00:00');
    expect(asked().map(text)).toEqual([GONE('Glass')]);
    useSettings.setState({ reminder: { times: [EVENING] } });
    await syncReminders();
    expect(asked()).toHaveLength(2);
  });

  it('without the permission, until it is given', async () => {
    phone.allowed = false;
    reworded();
    await live('2027-01-02T07:00:00');
    phone.allowed = true;
    await live('2027-01-03T07:00:00');
    expect(asked()).toHaveLength(1);
    expect(planned()).toEqual(MONTHLY);
  });

  it('about a place whose setup has not got to that question', async () => {
    useSettings.setState({ place: { locationId: 'village', choices: {} } });
    await live('2027-01-02T07:00:00');
    expect(phone.shown).toEqual([]);
  });

  it('about an own schedule or a container the user does not have', async () => {
    useSettings.getState().setCustom('household', { start: '2027-01-05', every: 2, unit: 'week' });
    reworded();
    await live('2027-01-02T07:00:00');
    useSettings.getState().choose('household', null);
    await live('2027-01-03T07:00:00');
    expect(asked()).toEqual([]);
  });
});
