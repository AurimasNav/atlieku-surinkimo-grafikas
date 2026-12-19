import { SOURCE_PAGE_URL } from './config';
import { checkOverdue, placeLastChecked, staleSources } from './freshness';
import type { Resolved } from './resolve';
import type { ScheduleData } from './schedule';

const now = new Date('2026-11-21T10:00:00Z');

const data: ScheduleData = {
  schemaVersion: 1,
  generatedAt: '2026-11-21T04:20:00Z',
  source: '',
  coverage: {},
  areas: [],
  providers: [
    { id: 'nemencine', name: 'UAB „Nemenčinės komunalininkas“', url: 'https://www.nemenkom.lt/', generatedAt: '2026-11-10T04:20:00Z' },
    { id: 'nemezio', name: 'UAB „Nemėžio komunalininkas“', url: 'https://www.nkom.lt/kita.html', generatedAt: '2026-11-21T04:20:00Z' },
  ],
};

const resolvedWith = (...providers: (string | undefined)[]): Resolved =>
  ({
    kinds: {},
    areas: providers.map((provider, i) => ({ id: `a${i}`, kind: 'household', name: '', dates: [], provider })),
  }) as unknown as Resolved;

it('uses only the relevant checks when one region failed and the primary file succeeded', () => {
  const state = {
    data,
    lastChecked: '2026-11-21T09:00:00Z',
    regions: { region: { providers: ['other'], checkedAt: '2026-11-14T09:00:00Z' } },
  };
  const place = { choices: {} };
  expect(placeLastChecked(place, resolvedWith('nemezio'), state)).toBe(state.lastChecked);
  expect(placeLastChecked(place, resolvedWith('other', undefined), state)).toBe(state.regions.region.checkedAt);
  expect(placeLastChecked(place, resolvedWith(), state)).toBeUndefined();
});

describe('staleSources', () => {
  it('names the companies whose data is over a week old', () => {
    expect(staleSources(data, { choices: {} }, resolvedWith(undefined, 'nemezio'), now)).toEqual([
      { name: 'UAB „Nemenčinės komunalininkas“', url: 'https://www.nemenkom.lt/', since: '2026-11-10T04:20:00Z' },
    ]);
  });

  it('is quiet when the data is fresh or the schedules are the user’s own', () => {
    expect(staleSources(data, { choices: {} }, resolvedWith('nemezio'), now)).toEqual([]);
    expect(
      staleSources(data, { choices: {} }, { kinds: {}, areas: [{ id: 'custom-glass', kind: 'glass', name: '', dates: [] }] } as unknown as Resolved, now),
    ).toEqual([]);
  });

  it('names the company and page a region file lists, and skips one it does not', () => {
    const sratc = 'https://www.sratc.lt/kalendoriaus-grafikai/';
    const regions: ScheduleData = {
      ...data,
      providers: [
        ...data.providers!,
        { id: 'siauliai', name: 'UAB „Šiaulių regiono atliekų tvarkymo centras“', url: sratc, generatedAt: '2026-11-01T16:48:12Z' },
      ],
    };
    expect(staleSources(regions, { choices: {} }, resolvedWith('siauliai', 'not-listed'), now)).toEqual([
      { name: 'UAB „Šiaulių regiono atliekų tvarkymo centras“', url: sratc, since: '2026-11-01T16:48:12Z' },
    ]);
  });

  it("links the company's page over http, as the data has kupkom.lt's", () => {
    const kupkom = 'http://www.kupkom.lt/atlieku-isvezimas/';
    const regions: ScheduleData = {
      ...data,
      providers: [
        ...data.providers!,
        { id: 'kupiskis', name: 'UAB „Kupiškio komunalininkas“', url: kupkom, generatedAt: '2026-11-01T13:28:33Z' },
        { id: 'odd', name: 'Odd', url: 'javascript:alert(1)', generatedAt: '2026-11-01T13:28:33Z' },
      ],
    };
    expect(staleSources(regions, { choices: {} }, resolvedWith('kupiskis', 'odd'), now)).toEqual([
      { name: 'UAB „Kupiškio komunalininkas“', url: kupkom, since: '2026-11-01T13:28:33Z' },
      { name: 'Odd', url: SOURCE_PAGE_URL, since: '2026-11-01T13:28:33Z' },
    ]);
  });

  it('uses the Kauno švara build time for a Kauno r. address', () => {
    const kauno = { eldership: 'e', eldershipName: 'E', town: 'T', street: '', house: '' };
    const withPersonal = { ...data, personals: [{ key: 'e|T||', areas: [], generatedAt: '2026-11-01T04:20:00Z' }] };
    expect(staleSources(withPersonal, { kauno, choices: {} }, resolvedWith(), now)).toEqual([
      { name: 'UAB „Kauno švara“', url: 'https://grafikai.svara.lt/', since: '2026-11-01T04:20:00Z' },
    ]);
  });

  describe("a Kauno r. address with UAB „Ekonovus“' glass and packaging", () => {
    const kauno = { eldership: 'e', eldershipName: 'E', town: 'T', street: '', house: '' };
    const place = { kauno, choices: {} };
    const svara = { id: 'kauno-svara', name: 'UAB „Kauno švara“', url: 'https://grafikai.svara.lt/' };
    const ekonovus = { id: 'ekonovus', name: 'UAB „Ekonovus“', url: 'https://www.ekonovus.lt/aptarnavimo-grafikai/' };
    // As kaunoAreas makes them: Ekonovus' glass, and Kauno švara's mixed waste.
    const areas = [
      { id: 'kauno-household', kind: 'household', name: '', dates: [] },
      { id: 'kauno-glass', kind: 'glass', name: '', dates: [], companies: ['ekonovus'] },
    ];
    const resolved = { kinds: {}, areas } as unknown as Resolved;
    // The file was built today; Ekonovus' part is the one it kept from 10 November.
    const saved = (svaraBuilt: string, ekonovusBuilt: string): ScheduleData => ({
      ...data,
      personals: [{ key: 'e|T||', areas: [], generatedAt: svaraBuilt, providers: [svara, { ...ekonovus, generatedAt: ekonovusBuilt }] }],
    });

    it("names Ekonovus when its part is over a week old, even though Kauno švara's is fresh", () => {
      expect(staleSources(saved('2026-11-21T04:20:00Z', '2026-11-10T04:30:00Z'), place, resolved, now)).toEqual([
        { name: 'UAB „Ekonovus“', url: 'https://www.ekonovus.lt/aptarnavimo-grafikai/', since: '2026-11-10T04:30:00Z' },
      ]);
      expect(staleSources(saved('2026-11-21T04:20:00Z', '2026-11-20T04:30:00Z'), place, resolved, now)).toEqual([]);
    });

    it('names both when the schedules of the address could not be refreshed for a week', () => {
      expect(staleSources(saved('2026-11-10T04:20:00Z', '2026-11-10T04:20:00Z'), place, resolved, now)).toEqual([
        { name: 'UAB „Kauno švara“', url: 'https://grafikai.svara.lt/', since: '2026-11-10T04:20:00Z' },
        { name: 'UAB „Ekonovus“', url: 'https://www.ekonovus.lt/aptarnavimo-grafikai/', since: '2026-11-10T04:20:00Z' },
      ]);
    });

    it("says nothing of Ekonovus when the address has none of its schedules, or only the user's own", () => {
      const stale = saved('2026-11-21T04:20:00Z', '2026-11-10T04:30:00Z');
      const svaraOnly = { kinds: {}, areas: [areas[0]] } as unknown as Resolved;
      expect(staleSources(stale, place, svaraOnly, now)).toEqual([]);
      const own = { kinds: {}, areas: [areas[0], { id: 'custom-glass', kind: 'glass', name: '', dates: [] }] } as unknown as Resolved;
      expect(staleSources(stale, place, own, now)).toEqual([]);
    });

    it('names only Kauno švara for schedules an older version saved, until the address is refreshed', () => {
      // What phones hold before this version's first refresh: an older version saved #126's
      // file without its companies, neither on the areas nor as the file's list.
      const old = { ...data, personals: [{ key: 'e|T||', areas: [], generatedAt: '2026-11-10T04:20:00Z' }] };
      const unnamed = { kinds: {}, areas: areas.map(({ companies: _, ...area }) => area) } as unknown as Resolved;
      expect(staleSources(old, place, unnamed, now)).toEqual([
        { name: 'UAB „Kauno švara“', url: 'https://grafikai.svara.lt/', since: '2026-11-10T04:20:00Z' },
      ]);
    });

    it('falls back to the file build time and the known page for a company the saved file does not list', () => {
      // Not a shape the app saves (it saves the companies with the file's list), but a list
      // without Ekonovus' entry must still name it.
      const old = { ...data, personals: [{ key: 'e|T||', areas: [], generatedAt: '2026-11-10T04:20:00Z' }] };
      expect(staleSources(old, place, resolved, now)).toEqual([
        { name: 'UAB „Kauno švara“', url: 'https://grafikai.svara.lt/', since: '2026-11-10T04:20:00Z' },
        { name: 'UAB „Ekonovus“', url: 'https://www.ekonovus.lt/aptarnavimo-grafikai/', since: '2026-11-10T04:20:00Z' },
      ]);
    });
  });

  it('names SĮ „Kaišiadorių paslaugos“ for a Kaišiadorių r. address saved from the Kauno švara data', () => {
    const kauno = { eldership: 'kruonio', eldershipName: 'Kruonio sen.', town: 'Kruonio k.', street: '', house: '3' };
    const personals = [{ key: 'kruonio|Kruonio k.||3', areas: [], generatedAt: '2026-11-01T04:20:00Z' }];
    const page = 'https://www.kaisiadoriupaslaugos.lt/kaisiadoriu-atlieku-isvezimo-grafikai/';
    const company = { name: 'SĮ „Kaišiadorių paslaugos“', url: page, since: '2026-11-01T04:20:00Z' };
    // Its name and page as the data lists them, or as the app knows them before that is downloaded.
    const listed = { ...data, personals, providers: [{ id: 'kaisiadorys', name: 'SĮ „Kaišiadorių paslaugos“', url: page }] };
    expect(staleSources(listed, { kauno, choices: {} }, resolvedWith(), now)).toEqual([company]);
    expect(staleSources({ ...data, personals }, { kauno, choices: {} }, resolvedWith(), now)).toEqual([company]);
  });
});

describe('checkOverdue', () => {
  it('is true after three days without a check', () => {
    expect(checkOverdue('2026-11-17T09:00:00Z', now)).toBe(true);
    expect(checkOverdue('2026-11-19T09:00:00Z', now)).toBe(false);
    expect(checkOverdue(undefined, now)).toBe(false);
  });
});
