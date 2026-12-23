import type { ReminderSettings } from './reminders';
import type { Area } from './schedule';
import { type EndSource, type KnownEnd, planEndNotices, scheduleEnds } from './schedule-end';

const area = (kind: Area['kind'], dates: string[], intervalDays?: number, id: string = kind): Area => ({
  id,
  kind,
  name: 'Test',
  dates,
  ...(intervalDays ? { intervalDays } : {}),
});
const evening = { daysBefore: 1 as const, hour: 19, minute: 0 };
const settings: ReminderSettings = { times: [evening] };
const home = (...areas: Area[]): EndSource[] => [{ place: 'home', where: 'village', areas }];
const now = new Date(2026, 11, 1, 8);

/** "<fire time> <kind until last date>…" of each notice. */
const plan = (sources: EndSource[], at = now, reminder = settings, told: KnownEnd[] = []) =>
  planEndNotices(scheduleEnds(sources, told), reminder, at, told).map(({ fireAt, ends }) => [
    fireAt.toString().slice(4, 21),
    ...ends.map(({ kind, last }) => `${kind} ${last}`),
  ]);

describe('planEndNotices', () => {
  it.each<[string, Area, string]>([
    ['on the last pickup day of a weekly schedule', area('household', ['2026-12-23', '2026-12-30'], 7), 'Dec 30 2026 19:00'],
    ['a week before the next pickup of a two-week one', area('household', ['2026-12-16', '2026-12-30'], 14), 'Jan 06 2027 19:00'],
    ['a week before the next quarter', area('glass', ['2026-12-28'], 91), 'Mar 22 2027 19:00'],
    ['by the last two dates without an interval', area('packaging', ['2026-12-01', '2026-12-29']), 'Jan 19 2027 19:00'],
    ['a quarter on for glass with one date', area('glass', ['2026-12-28']), 'Mar 15 2027 19:00'],
    ['on the last pickup day when nothing else is known', area('packaging', ['2026-12-28']), 'Dec 28 2026 19:00'],
    // Pickups close together around a holiday.
    ['never before the last pickup', area('household', ['2026-12-29', '2026-12-31'], 2), 'Dec 31 2026 19:00'],
    ['for green waste that stops in November only before the next season', area('green', ['2026-11-04', '2026-11-18'], 14), 'Mar 25 2027 19:00'],
    ['for green waste that stops before that like any other', area('green', ['2027-09-29', '2027-10-13'], 14), 'Oct 20 2027 19:00'],
  ])('comes %s', (_, end, at) => {
    expect(plan(home(end))).toEqual([[at, `${end.kind} ${end.dates.at(-1)}`]]);
  });

  it('comes the next evening when its time has passed', () => {
    const past = home(area('household', ['2026-12-23', '2026-12-30'], 7));
    expect(plan(past, new Date(2026, 11, 31, 18, 59))).toEqual([['Dec 31 2026 19:00', 'household 2026-12-30']]);
    expect(plan(past, new Date(2026, 11, 31, 19, 0))).toEqual([['Jan 01 2027 19:00', 'household 2026-12-30']]);
  });

  it("comes at the user's evening time, and at 19:00 for one with morning reminders only", () => {
    const end = home(area('household', ['2026-12-30'], 7));
    const morning = { daysBefore: 0 as const, hour: 5, minute: 0 };
    expect(plan(end, now, { times: [morning, { ...evening, hour: 20, minute: 30 }] })[0][0]).toBe('Dec 30 2026 20:30');
    expect(plan(end, now, { times: [morning] })[0][0]).toBe('Dec 30 2026 19:00');
  });

  it('speaks for every type that has ended or ends within a week', () => {
    const areas = [
      area('household', ['2026-12-28'], 7),
      area('packaging', ['2027-01-04'], 28),
      area('glass', ['2026-10-15'], 91),
      area('food', ['2027-01-05'], 7),
      area('green', ['2026-11-18'], 14),
    ];
    expect(plan(home(...areas))).toEqual([
      ['Dec 28 2026 19:00', 'household 2026-12-28', 'packaging 2027-01-04', 'glass 2026-10-15'],
      ['Jan 05 2027 19:00', 'food 2027-01-05'],
    ]);
  });

  it('leaves out what the user was told, own schedules, types without dates and those without reminders', () => {
    const told: KnownEnd = { place: 'home', where: 'village', kind: 'household', last: '2026-12-28', at: '' };
    const areas = [
      area('household', ['2026-12-28'], 7),
      area('packaging', ['2026-12-28'], 7, 'custom-packaging'),
      { ...area('glass', []), note: 'kas antras mėnesio antradienis' },
      area('food', ['2026-12-28'], 7),
    ];
    expect(plan(home(...areas), now, { times: [evening], kinds: { food: [] } }, [told])).toEqual([]);
    // Another saved place, another address of this one, a week more of dates: another end.
    const household = (last: string) => area('household', [last], 7);
    expect(plan([{ place: 'cottage', where: 'village', areas: [areas[0]] }], now, settings, [told])).toHaveLength(1);
    expect(plan([{ place: 'home', where: 'town', areas: [areas[0]] }], now, settings, [told])).toHaveLength(1);
    expect(plan(home(household('2027-01-04')), now, settings, [told])).toHaveLength(1);
    // The last date moved by some days: the same one.
    expect(plan(home(household('2027-01-03')), now, settings, [told])).toEqual([]);
    expect(plan(home(household('2026-12-22')), now, settings, [told])).toEqual([]);
  });

  it('plans two notices at most, the first ones', () => {
    const areas = [area('household', ['2027-01-04'], 7), area('packaging', ['2027-02-01'], 7), area('glass', ['2027-03-01'], 7)];
    expect(plan(home(...areas)).map(([at]) => at)).toEqual(['Jan 04 2027 19:00', 'Feb 01 2027 19:00']);
  });
});
