import { customDates, customPreview, NEXT_PICKUP_DAYS, REPEAT_OPTIONS, tidyExceptions } from './custom-schedule';
import { parseIsoDate, toIsoDate } from './dates';

const today = new Date(2026, 9, 11); // Sunday, 11 October 2026

describe('customDates', () => {
  it('repeats every 2 weeks from the given date', () => {
    const dates = customDates({ start: '2026-10-15', every: 2, unit: 'week' }, today);
    expect(dates.slice(0, 3)).toEqual(['2026-10-15', '2026-10-29', '2026-11-12']);
  });

  it('continues a past start date on the same rhythm', () => {
    // Started on a Thursday in summer, every 2 weeks: the rhythm must not shift.
    const dates = customDates({ start: '2026-06-11', every: 2, unit: 'week' }, today);
    expect(dates[0]).toBe('2026-10-15');
    expect(new Set(dates.map((d) => new Date(d).getDay())).size).toBe(1);
  });

  it('keeps the weekday position monthly (2nd Tuesday)', () => {
    const dates = customDates({ start: '2026-10-13', every: 1, unit: 'month' }, today);
    expect(dates.slice(0, 4)).toEqual(['2026-10-13', '2026-11-10', '2026-12-08', '2027-01-12']);
  });

  it('treats a 5th weekday as the last one of the month', () => {
    const dates = customDates({ start: '2026-10-30', every: 1, unit: 'month' }, today); // 5th Friday
    expect(dates.slice(0, 3)).toEqual(['2026-10-30', '2026-11-27', '2026-12-25']);
  });

  it('supports every 3 months and covers about a year', () => {
    const dates = customDates({ start: '2026-10-13', every: 3, unit: 'month' }, today);
    expect(dates).toEqual(['2026-10-13', '2027-01-12', '2027-04-13', '2027-07-13', '2027-10-12']);
  });

  it('offers every 12 weeks, as UAB „Ekonovus“ empties most glass containers in Kauno r.', () => {
    expect(REPEAT_OPTIONS).toContainEqual({ every: 12, unit: 'week' });
    // Its "kas 84 dienas" from a pickup on 21 September: the same dates as its schedule eg-6417.
    const dates = customDates({ start: '2026-09-21', every: 12, unit: 'week' }, today);
    expect(dates.slice(0, 4)).toEqual(['2026-12-14', '2027-03-08', '2027-05-31', '2027-08-23']);
  });

  it('crosses daylight saving time without drifting', () => {
    const dates = customDates({ start: '2026-10-22', every: 1, unit: 'week' }, today);
    expect(dates.slice(0, 2)).toEqual(['2026-10-22', '2026-10-29']); // DST ends 25 Oct
  });
});

describe('exceptions', () => {
  const rule = { start: '2026-10-15', every: 2, unit: 'week' as const };

  it('skips a regular date and adds an extra one', () => {
    const dates = customDates({ ...rule, skip: ['2026-10-29'], extra: ['2026-10-31', '2026-10-01'] }, today);
    expect(dates.slice(0, 3)).toEqual(['2026-10-15', '2026-10-31', '2026-11-12']);
  });

  it('previews skipped dates so they can be brought back', () => {
    expect(customPreview({ ...rule, skip: ['2026-10-29'], extra: ['2026-10-31'] }, today, 4)).toEqual([
      { date: '2026-10-15', status: 'regular' },
      { date: '2026-10-29', status: 'skipped' },
      { date: '2026-10-31', status: 'extra' },
      { date: '2026-11-12', status: 'regular' },
    ]);
  });

  it('tidies away past dates and skips the rhythm no longer has', () => {
    expect(
      tidyExceptions({ ...rule, skip: ['2026-10-01', '2026-10-29', '2026-10-30'], extra: ['2026-10-02', '2026-11-12', '2026-11-13'] }, today),
    ).toEqual({ ...rule, skip: ['2026-10-29'], extra: ['2026-11-13'] });
    expect(tidyExceptions({ ...rule, skip: ['2026-10-01'] }, today)).toEqual(rule);
  });
});

describe('NEXT_PICKUP_DAYS', () => {
  it('lets the next pickup of every rhythm be picked, the day after any pickup of a year', () => {
    // The 4th Monday every 3 months: picked on 29 Nov, the next is 22 Feb, 85 days ahead.
    expect(customDates({ start: '2026-11-23', every: 3, unit: 'month' }, new Date(2026, 10, 29))[0]).toBe('2027-02-22');
    let farthest = 0;
    for (const { every, unit } of REPEAT_OPTIONS) {
      for (let day = 0; day < 366; day++) {
        const pickup = new Date(2026, 0, 1 + day);
        const next = new Date(pickup.getFullYear(), pickup.getMonth(), pickup.getDate() + 1);
        const [first] = customDates({ start: toIsoDate(pickup), every, unit }, next);
        const ahead = Math.round((parseIsoDate(first).getTime() - next.getTime()) / 86_400_000);
        farthest = Math.max(farthest, ahead);
        // The strip's days are today + 0 … today + NEXT_PICKUP_DAYS - 1.
        expect(ahead).toBeLessThan(NEXT_PICKUP_DAYS);
      }
    }
    expect(NEXT_PICKUP_DAYS).toBe(99);
    expect(farthest).toBeGreaterThan(84);
  });
});
