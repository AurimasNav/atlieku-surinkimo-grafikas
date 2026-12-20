import { labelChanges } from '@/lib/changes';
import { storage } from '@/lib/storage';
import { kaisiadorysMove } from '@/lib/kaisiadorys';
import { type KaunoAddress, kaunoKey } from '@/lib/kauno';
import { resolvePlace } from '@/lib/resolve';
import { personalsOf, type ScheduleData } from '@/lib/schedule';

import { useSchedule } from './schedule';
import { allPlaces, useSettings } from './settings';

jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: jest.fn(), removeItem: () => undefined },
}));

const data: ScheduleData = { schemaVersion: 1, generatedAt: '', source: '', coverage: {}, areas: [], locations: [] };
const saved: KaunoAddress = {
  eldership: 'akademijos',
  eldershipName: 'Akademijos sen.',
  town: 'Akademija',
  street: 'Vynuogyno g.',
  house: '9',
};
const files: Record<string, unknown> = {
  'kauno-r/schedule.json': {
    schemaVersion: 1,
    generatedAt: '',
    areas: [{ id: 'kh', kind: 'household', rule: 'kas 14 dienų', dates: ['2026-11-25'] }],
    elderships: [{ id: 'akademijos', name: 'Akademijos sen.', towns: ['Akademijos mstl.'] }],
  },
  'kauno-r/addresses/akademijos.json': {
    eldership: 'Akademijos sen.',
    towns: { 'Akademijos mstl.': { 'Vynuogyno g.': { '9': [0] } } },
    aliases: { Akademija: { 'Vynuogyno g.': { '9': ['akademijos', 'Akademijos mstl.', 'Vynuogyno g.', '9'] } } },
  },
  'schedule.json': data,
};

beforeEach(() => {
  globalThis.fetch = jest.fn(async (url: string) => {
    const file = Object.keys(files).find((name) => String(url).endsWith(`atlieku-surinkimo-grafikas/${name}`));
    return file
      ? { ok: true, status: 200, headers: { get: (): null => null }, json: async () => files[file] }
      : { ok: false, status: 404, headers: { get: (): null => null } };
  }) as unknown as typeof fetch;
});

const region = (dates: string[]) => ({
  ...data,
  providers: [{ id: 'mazeikiai', name: 'TRATC', url: 'https://tratc.lt/' }],
  areas: [{ id: 'f-1', kind: 'food', name: 'Žemaitės g.', dates, provider: 'mazeikiai' }],
  locations: [{ id: 'g2', name: 'Mažeikiai', type: 'm.', district: 'Mažeikių', provider: 'mazeikiai' }],
});
const main: ScheduleData = {
  ...data,
  areas: [{ id: 'h-1', kind: 'household', name: 'Riešė', dates: ['2026-11-20'] }],
  locations: [{ id: 'g1', name: 'Riešė', type: 'k.', district: 'Riešės' }],
};
const ids = () => useSchedule.getState().data?.areas.map((area) => area.id);

it('keeps independent histories for duplicate names and purges removed places offline', () => {
  const place = { kauno: saved, choices: {} };
  useSettings.setState({
    placeId: 'home', place: { locationId: 'g1', choices: {} }, placeName: 'Cabin',
    otherPlaces: [{ id: 'other', name: 'Cabin', place }],
  });
  useSchedule.setState({ data: { ...main, personals: [{ key: kaunoKey(saved), areas: [] }] }, changes: [] });
  const change = { kind: 'food' as const, to: '2099-12-01', place: 'Cabin' };
  useSchedule.getState().addChanges(['home', 'other', 'other'].map((placeId) => ({ ...change, placeId })));
  const changes = useSchedule.getState().changes;
  expect(changes).toHaveLength(2);
  expect(changes.every((c) => !c.place)).toBe(true);
  expect(labelChanges(changes, 'other', [{ id: 'home', label: 'New name' }]).map((c) => c.place)).toEqual(['New name', undefined]);
  useSettings.getState().removePlace('other');
  useSchedule.getState().pruneRemovedPlaces();
  expect(useSchedule.getState().changes.map((c) => c.placeId)).toEqual(['home']);
  expect(personalsOf(useSchedule.getState().data)).toEqual([]);
  useSettings.setState({ placeName: undefined });
  useSchedule.getState().dismissChanges();
});

describe('other regions', () => {
  beforeEach(() => {
    useSettings.setState({ place: null });
    useSchedule.setState({ data: null, etag: undefined, regions: undefined });
    files['schedule.json'] = main;
    files['mazeikiu-r/schedule.json'] = region(['2026-11-24']);
  });
  afterEach(() => {
    files['schedule.json'] = data;
    delete files['mazeikiu-r/schedule.json'];
    delete files['klaipedos-r/schedule.json'];
  });

  it('are merged into one list of places and rows', async () => {
    expect(await useSchedule.getState().refresh()).toBe(true);
    const merged = useSchedule.getState().data;
    expect(ids()).toEqual(['h-1', 'f-1']);
    expect(merged?.locations?.map((location) => location.name)).toEqual(['Riešė', 'Mažeikiai']);
    expect(merged?.providers?.map((provider) => provider.id)).toEqual(['mazeikiai']);
  });

  it('retains the last good region on invalid dates and recovers on the next refresh', async () => {
    await useSchedule.getState().refresh();
    const dates = () => useSchedule.getState().data?.areas.find((area) => area.id === 'f-1')?.dates;
    files['mazeikiu-r/schedule.json'] = region(['2026-02-30']);
    await useSchedule.getState().refresh();
    expect(dates()).toEqual(['2026-11-24']);
    files['mazeikiu-r/schedule.json'] = region(['2026-12-01']);
    await useSchedule.getState().refresh();
    expect(dates()).toEqual(['2026-12-01']);
  });

  it('keeps cached data and its ETag on a malformed primary file', async () => {
    useSchedule.setState({ data: main, etag: 'good' });
    jest.mocked(storage.setItem).mockClear();
    files['schedule.json'] = { ...main, areas: {} };
    expect(await useSchedule.getState().refresh()).toBe(false);
    expect(useSchedule.getState()).toMatchObject({ data: main, etag: 'good', error: 'loadFailed', refreshing: false });
    expect(storage.setItem).not.toHaveBeenCalled();
  });

  it('rejects broken street references before replacing cached dates', async () => {
    useSchedule.setState({ data: main, etag: 'good' });
    files['schedule.json'] = {
      ...main,
      locations: [{ ...main.locations![0], schedule: { household: { streets: { s1: ['missing'] } } } }],
    };
    expect(await useSchedule.getState().refresh()).toBe(false);
    expect(useSchedule.getState().data).toBe(main);
  });

  it('keeps the Kaunas schedule saved during an earlier refresh', async () => {
    useSchedule.setState({ data: main });
    const running = useSchedule.getState().refresh();
    await Promise.resolve();
    expect(globalThis.fetch).toHaveBeenCalled();
    useSettings.getState().setKaunoAddress(saved);
    const personal = { key: kaunoKey(saved), generatedAt: '2026-12-19', areas: main.areas };
    useSchedule.getState().setPersonal(personal);
    expect(await running).toBe(true);
    expect(personalsOf(useSchedule.getState().data)).toEqual([{ ...personal, checkedAt: expect.any(String) }]);
  });

  it('are replaced, not added twice, when their file changes', async () => {
    await useSchedule.getState().refresh();
    files['mazeikiu-r/schedule.json'] = region(['2026-12-08']);
    await useSchedule.getState().refresh();
    expect(ids()).toEqual(['h-1', 'f-1']);
    expect(useSchedule.getState().data?.areas[1].dates).toEqual(['2026-12-08']);
  });

  it('are merged each on its own', async () => {
    files['klaipedos-r/schedule.json'] = {
      ...data,
      providers: [{ id: 'klaipedos', name: 'Gargždų švara', url: 'https://www.gargzdusvara.eu/' }],
      areas: [{ id: 'z-1', kind: 'green', name: 'Ablingos k.', dates: ['2026-11-27'], provider: 'klaipedos' }],
      locations: [{ id: 'g3', name: 'Ablinga', type: 'k.', district: 'Endriejavo', provider: 'klaipedos' }],
    };
    await useSchedule.getState().refresh();
    expect(ids()).toEqual(['h-1', 'f-1', 'z-1']);
    // One region's file can't be downloaded: its saved part stays, the other one is updated.
    delete files['klaipedos-r/schedule.json'];
    files['mazeikiu-r/schedule.json'] = region(['2026-12-08']);
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(ids()).toEqual(['h-1', 'f-1', 'z-1']);
    expect(useSchedule.getState().data?.areas[1].dates).toEqual(['2026-12-08']);
    expect(useSchedule.getState().data?.providers?.map((provider) => provider.id)).toEqual(['mazeikiai', 'klaipedos']);
  });

  it('keep their saved part when their file cannot be downloaded', async () => {
    await useSchedule.getState().refresh();
    const url = Object.keys(useSchedule.getState().regions!)[0];
    const checkedAt = '2026-11-01T10:00:00Z';
    useSchedule.setState({ regions: { [url]: { ...useSchedule.getState().regions![url], checkedAt } } });
    delete files['mazeikiu-r/schedule.json'];
    files['schedule.json'] = { ...main, generatedAt: 'later' };
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(useSchedule.getState().data?.generatedAt).toBe('later');
    expect(ids()).toEqual(['h-1', 'f-1']);
    expect(useSchedule.getState().error).toBeNull();
    expect(useSchedule.getState().regions![url].checkedAt).toBe(checkedAt);
  });

  it('are only downloaded again when their file changed', async () => {
    // A server that answers 304 to the ETag it gave.
    const etags: Record<string, string> = { 'schedule.json': 'm1', 'mazeikiu-r/schedule.json': 'r1' };
    const sent: Record<string, string | undefined> = {};
    globalThis.fetch = jest.fn(async (url: string, init?: { headers?: Record<string, string> }) => {
      const name = Object.keys(etags).find((file) => String(url).endsWith(`atlieku-surinkimo-grafikas/${file}`));
      if (!name) return { ok: false, status: 404, headers: { get: (): null => null } }; // the other regions
      sent[name] = init?.headers?.['If-None-Match'];
      const headers = { get: () => etags[name] };
      return sent[name] === etags[name]
        ? { ok: false, status: 304, headers }
        : { ok: true, status: 200, headers, json: async () => files[name] };
    }) as unknown as typeof fetch;

    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(sent).toEqual({ 'schedule.json': undefined, 'mazeikiu-r/schedule.json': undefined });
    // Nothing changed: both answer 304.
    const cachedData = useSchedule.getState().data;
    const url = Object.keys(useSchedule.getState().regions!)[0];
    useSchedule.setState({ regions: { [url]: { ...useSchedule.getState().regions![url], checkedAt: undefined } } });
    jest.mocked(storage.setItem).mockClear();
    expect(await useSchedule.getState().refresh()).toBe(false);
    expect(useSchedule.getState().data).toBe(cachedData);
    expect(storage.setItem).toHaveBeenCalledTimes(1);
    expect(useSchedule.getState().regions![url].checkedAt).toBe(useSchedule.getState().lastChecked);
    expect(sent).toEqual({ 'schedule.json': 'm1', 'mazeikiu-r/schedule.json': 'r1' });
    expect(ids()).toEqual(['h-1', 'f-1']);

    // Only the region changed.
    etags['mazeikiu-r/schedule.json'] = 'r2';
    files['mazeikiu-r/schedule.json'] = region(['2026-12-08']);
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(useSchedule.getState().data?.areas.map((area) => area.dates[0])).toEqual(['2026-11-20', '2026-12-08']);
    expect(useSchedule.getState().etag).toBe('m1');

    // Only the main file changed: the region's saved part moves into the new data.
    etags['schedule.json'] = 'm2';
    files['schedule.json'] = { ...main, generatedAt: 'later' };
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(useSchedule.getState().data?.generatedAt).toBe('later');
    expect(useSchedule.getState().data?.areas.map((area) => area.dates[0])).toEqual(['2026-11-20', '2026-12-08']);
    expect(useSchedule.getState().regions).toEqual({
      [Object.keys(useSchedule.getState().regions!)[0]]: { etag: 'r2', providers: ['mazeikiai'], checkedAt: useSchedule.getState().lastChecked },
    });
  });

  it('drop the rows of a company their file no longer lists', async () => {
    await useSchedule.getState().refresh();
    const renamed = region(['2026-12-08']);
    files['mazeikiu-r/schedule.json'] = {
      ...renamed,
      providers: [{ ...renamed.providers[0], id: 'tratc' }],
      areas: renamed.areas.map((area) => ({ ...area, id: 'f-2', provider: 'tratc' })),
      locations: renamed.locations.map((location) => ({ ...location, provider: 'tratc' })),
    };
    await useSchedule.getState().refresh();
    expect(ids()).toEqual(['h-1', 'f-2']);
    expect(useSchedule.getState().data?.providers?.map((provider) => provider.id)).toEqual(['tratc']);
  });

  it('do not hold back the main data when they were never downloaded', async () => {
    delete files['mazeikiu-r/schedule.json'];
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(ids()).toEqual(['h-1']);
  });
});

describe('regions.json', () => {
  // A region folder this app version doesn't have in config.REGION_URLS.
  const panevezys = (dates: string[]) => ({
    ...data,
    providers: [{ id: 'panevezys', name: 'PRATC', url: 'https://www.pratc.lt/' }],
    areas: [{ id: 'p-1', kind: 'household', name: 'Velžys', dates, provider: 'panevezys' }],
    locations: [{ id: 'g4', name: 'Velžys', type: 'k.', district: 'Velžio', provider: 'panevezys' }],
  });
  const settlements = (path: string, providers: string[]) => ({
    path,
    kind: 'settlements',
    files: ['schedule.json', 'addresses.json'],
    providers,
  });
  const listing = (...regions: object[]) => ({
    schemaVersion: 1,
    regions: [settlements('', ['nemencine']), settlements('mazeikiu-r/', ['mazeikiai']), ...regions],
  });
  const dates = (id: string) => useSchedule.getState().data?.areas.find((area) => area.id === id)?.dates;
  const added = ['regions.json', 'mazeikiu-r/schedule.json', 'panevezio-ratc/schedule.json', 'naujas/schedule.json'];

  beforeEach(() => {
    useSettings.setState({ place: null });
    useSchedule.setState({ data: null, etag: undefined, regions: undefined, index: undefined, indexEtag: undefined });
    files['schedule.json'] = main;
    files['mazeikiu-r/schedule.json'] = region(['2026-11-24']);
    files['panevezio-ratc/schedule.json'] = panevezys(['2026-11-26']);
    files['regions.json'] = listing(settlements('panevezio-ratc/', ['panevezys']));
  });
  afterEach(() => {
    files['schedule.json'] = data;
    for (const name of added) delete files[name];
    useSchedule.setState({ regions: undefined, index: undefined, indexEtag: undefined });
  });

  it('adds the regions only the index lists, and saves the index', async () => {
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(ids()).toEqual(['h-1', 'f-1', 'p-1']);
    expect(useSchedule.getState().data?.providers?.map((provider) => provider.id)).toEqual(['mazeikiai', 'panevezys']);
    expect(useSchedule.getState().index?.regions.map((entry) => entry.path)).toEqual(['', 'mazeikiu-r/', 'panevezio-ratc/']);
  });

  it('downloads the built-in regions when there is no index', async () => {
    delete files['regions.json'];
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(ids()).toEqual(['h-1', 'f-1']);
    expect(useSchedule.getState().index).toBeUndefined();
    expect(useSchedule.getState().error).toBeNull();
  });

  it('uses the saved index when regions.json cannot be downloaded', async () => {
    await useSchedule.getState().refresh();
    delete files['regions.json'];
    files['panevezio-ratc/schedule.json'] = panevezys(['2026-12-10']);
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(dates('p-1')).toEqual(['2026-12-10']);
    expect(useSchedule.getState().index?.regions).toHaveLength(3);
    expect(useSchedule.getState().error).toBeNull();
  });

  it('keeps the saved part of a region of the index that cannot be downloaded', async () => {
    await useSchedule.getState().refresh();
    delete files['panevezio-ratc/schedule.json'];
    files['schedule.json'] = { ...main, generatedAt: 'later' };
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(useSchedule.getState().data?.generatedAt).toBe('later');
    expect(ids()).toEqual(['h-1', 'f-1', 'p-1']);
  });

  it('skips the regions and fields it does not know, and reads the rest', async () => {
    files['naujas/schedule.json'] = panevezys(['2026-11-30']);
    files['regions.json'] = {
      ...listing(
        { path: 'kauno-r/', kind: 'addresses', files: ['schedule.json', 'points.json'], elderships: ['akademijos'] },
        { path: 'naujas/', kind: 'routes', files: ['schedule.json', 'routes.json'], providers: ['naujas'] },
        { ...settlements('panevezio-ratc/', ['panevezys']), municipalities: ['Panevėžio r.'], bytes: 1024 },
      ),
      generatedAt: '2026-11-22T04:30:00+00:00',
      checksums: { 'schedule.json': 'abc' },
    };
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(ids()).toEqual(['h-1', 'f-1', 'p-1']);
    const requested = jest.mocked(globalThis.fetch).mock.calls.map(([url]) => String(url));
    expect(requested.filter((url) => url.includes('/naujas/'))).toEqual([]);
    expect(useSchedule.getState().index?.regions.map((entry) => entry.path)).toEqual(['', 'mazeikiu-r/', 'panevezio-ratc/']);
  });

  it('keeps the saved index when regions.json is of a newer format', async () => {
    await useSchedule.getState().refresh();
    files['regions.json'] = { schemaVersion: 2, regions: [] };
    files['panevezio-ratc/schedule.json'] = panevezys(['2026-12-10']);
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(dates('p-1')).toEqual(['2026-12-10']);
    expect(useSchedule.getState().index?.schemaVersion).toBe(1);
  });

  it('takes a region a newer index no longer lists off the phone, but not a built-in one', async () => {
    await useSchedule.getState().refresh();
    files['regions.json'] = { schemaVersion: 1, regions: [settlements('', ['nemencine'])] };
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(ids()).toEqual(['h-1', 'f-1']);
    expect(useSchedule.getState().data?.locations?.map((location) => location.id)).toEqual(['g1', 'g2']);
    expect(useSchedule.getState().data?.providers?.map((provider) => provider.id)).toEqual(['mazeikiai']);
    expect(Object.keys(useSchedule.getState().regions ?? {}).some((url) => url.endsWith('/panevezio-ratc'))).toBe(false);
  });

  it('costs a 304 and no parsing for each file that has not changed', async () => {
    // A server that answers 304 to the ETag it gave, and notes which files were read.
    const etags: Record<string, string> = {
      'schedule.json': 'm1',
      'regions.json': 'i1',
      'mazeikiu-r/schedule.json': 'r1',
      'panevezio-ratc/schedule.json': 'p1',
    };
    const sent: Record<string, string | undefined> = {};
    const read: string[] = [];
    globalThis.fetch = jest.fn(async (url: string, init?: { headers?: Record<string, string> }) => {
      const name = Object.keys(etags).find((file) => String(url).endsWith(`atlieku-surinkimo-grafikas/${file}`));
      if (!name) return { ok: false, status: 404, headers: { get: (): null => null } }; // the other regions
      sent[name] = init?.headers?.['If-None-Match'];
      const headers = { get: () => etags[name] };
      if (sent[name] === etags[name]) return { ok: false, status: 304, headers };
      return { ok: true, status: 200, headers, json: async () => (read.push(name), files[name]) };
    }) as unknown as typeof fetch;

    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(read.sort()).toEqual(Object.keys(etags).sort());
    expect(useSchedule.getState().indexEtag).toBe('i1');

    // Nothing changed: every file answers 304, and none is read.
    read.length = 0;
    expect(await useSchedule.getState().refresh()).toBe(false);
    expect(sent).toEqual({
      'schedule.json': 'm1',
      'regions.json': 'i1',
      'mazeikiu-r/schedule.json': 'r1',
      'panevezio-ratc/schedule.json': 'p1',
    });
    expect(read).toEqual([]);
    expect(ids()).toEqual(['h-1', 'f-1', 'p-1']);
    expect(useSchedule.getState().index?.regions).toHaveLength(3);

    // A deploy that only changed the region of the index: just its file is read again.
    etags['panevezio-ratc/schedule.json'] = 'p2';
    files['panevezio-ratc/schedule.json'] = panevezys(['2026-12-10']);
    expect(await useSchedule.getState().refresh()).toBe(true);
    expect(read).toEqual(['panevezio-ratc/schedule.json']);
    expect(dates('p-1')).toEqual(['2026-12-10']);
    expect(dates('f-1')).toEqual(['2026-11-24']);
  });
});

describe('refreshing a Kauno r. address', () => {
  it.each(['edit', 'remove', 'fail'])('handles a concurrent address operation during a 304 (%s)', async (operation) => {
    const key = kaunoKey(saved);
    const old = { key, areas: [] };
    useSettings.setState({ placeId: 'home', place: { kauno: saved, choices: {} }, otherPlaces: [] });
    useSchedule.setState({ data: { ...main, personal: old }, etag: 'cached', regions: {} });
    globalThis.fetch = jest.fn(async (_url: string, init?: RequestInit) =>
      init?.headers ? { status: 304 } : { status: 404, ok: false },
    ) as unknown as typeof fetch;
    const running = useSchedule.getState().refresh();
    if (operation === 'edit') useSchedule.getState().setPersonal({ key, areas: main.areas });
    if (operation === 'remove') useSettings.getState().removePlace('home');
    await running;
    const result = personalsOf(useSchedule.getState().data);
    if (operation === 'edit') expect(result).toEqual([{ key, areas: main.areas, checkedAt: expect.any(String) }]);
    if (operation === 'remove') expect(result).toEqual([]);
    if (operation === 'fail') expect(result).toEqual([{ ...old, checkedAt: null }]);
    expect(useSchedule.getState().error).toBeNull();
  });

  it('moves an address saved with a merged spelling to the one the data uses now', async () => {
    useSettings.setState({ place: { kauno: saved, choices: { green: null } } });
    useSchedule.setState({ data, etag: undefined });
    await useSchedule.getState().refresh();
    const place = useSettings.getState().place;
    expect(place?.kauno).toEqual({ ...saved, town: 'Akademijos mstl.' });
    // Answers given for the address stay.
    expect(place?.choices).toEqual({ green: null });
    expect(useSchedule.getState().data?.personals).toEqual([
      {
        key: 'akademijos|Akademijos mstl.|Vynuogyno g.|9',
        checkedAt: useSchedule.getState().lastChecked,
        areas: [expect.objectContaining({ kind: 'household', dates: ['2026-11-25'] })],
        generatedAt: '',
      },
    ]);
  });

  describe('with a merged spelling', () => {
    beforeEach(() => {
      useSettings.setState({ place: { kauno: saved, choices: {} }, otherPlaces: [] });
      useSchedule.setState({ data, etag: undefined });
    });

    it('saves the new spelling in the same step as its dates, so a re-plan finds them', async () => {
      // What a re-plan sees: a change of the settings plans the reminders on the next tick (`syncReminders`).
      const seen: string[][] = [];
      const unsubscribe = useSettings.subscribe(() => {
        Promise.resolve().then(() => seen.push(personalsOf(useSchedule.getState().data).map((p) => p.key)));
      });
      try {
        await useSchedule.getState().refresh();
      } finally {
        unsubscribe();
      }
      expect(seen).toEqual([['akademijos|Akademijos mstl.|Vynuogyno g.|9']]);
    });

    it('keeps the saved spelling when the refresh fails after reading the address', async () => {
      const schedule = files['schedule.json'];
      delete files['schedule.json'];
      try {
        expect(await useSchedule.getState().refresh()).toBe(false);
      } finally {
        files['schedule.json'] = schedule;
      }
      // The next refresh moves it, with its dates.
      expect(useSettings.getState().place?.kauno).toEqual(saved);
      expect(useSchedule.getState().data).toBe(data);
    });
  });

  it('keeps the schedules of every saved place, and those of a place it could not download', async () => {
    const other = { ...saved, town: 'Akademijos mstl.', house: '11' };
    const keptAreas = [{ id: 'old', kind: 'household' as const, name: '', dates: ['2026-11-30'] }];
    useSettings.setState({
      place: { kauno: saved, choices: {} },
      otherPlaces: [{ id: 'summer', place: { kauno: other, choices: {} } }],
    });
    useSchedule.setState({ data: { ...data, personal: { key: kaunoKey(other), areas: keptAreas } }, etag: undefined });
    await useSchedule.getState().refresh();
    const personals = useSchedule.getState().data?.personals ?? [];
    expect(personals.map((p) => p.key)).toEqual(['akademijos|Akademijos mstl.|Vynuogyno g.|9', kaunoKey(other)]);
    // House 11 isn't in the address file: the dates saved before stay.
    expect(personals[1].areas).toEqual(keptAreas);
    expect(useSchedule.getState().data?.personal).toBeUndefined();
  });

  it("keeps UAB „Ekonovus“' glass with its company, and the file's companies with their build times", async () => {
    const before = files['kauno-r/schedule.json'];
    files['kauno-r/schedule.json'] = {
      ...(before as object),
      generatedAt: '2026-11-28T22:49:49+00:00',
      providers: [
        { id: 'kauno-svara', name: 'UAB „Kauno švara“', url: 'https://grafikai.svara.lt/', source: 'https://kaunosvara.sharepoint.com/x' },
        { id: 'ekonovus', name: 'UAB „Ekonovus“', url: 'https://www.ekonovus.lt/aptarnavimo-grafikai/', generatedAt: '2026-11-21T22:49:48+00:00', stats: {} },
      ],
      areas: [
        { id: 'kh', kind: 'household', rule: 'kas 14 dienų', dates: ['2026-11-25'] },
        { id: 'eg-6417', kind: 'glass', rule: 'kas 84 dienas', dates: ['2026-12-14'], provider: 'ekonovus' },
      ],
    };
    const addressesBefore = files['kauno-r/addresses/akademijos.json'];
    files['kauno-r/addresses/akademijos.json'] = { eldership: 'Akademijos sen.', towns: { 'Akademijos mstl.': { 'Vynuogyno g.': { '9': [0, 1] } } } };
    try {
      const address = { ...saved, town: 'Akademijos mstl.' };
      useSettings.setState({ place: { kauno: address, choices: {} }, otherPlaces: [] });
      useSchedule.setState({ data, etag: undefined });
      await useSchedule.getState().refresh();
      const [personal] = personalsOf(useSchedule.getState().data);
      expect(personal.areas.find((area) => area.kind === 'glass')).toEqual(expect.objectContaining({ dates: ['2026-12-14'], companies: ['ekonovus'] }));
      expect(personal.generatedAt).toBe('2026-11-28T22:49:49+00:00');
      expect(personal.providers).toEqual([
        { id: 'kauno-svara', name: 'UAB „Kauno švara“', url: 'https://grafikai.svara.lt/' },
        { id: 'ekonovus', name: 'UAB „Ekonovus“', url: 'https://www.ekonovus.lt/aptarnavimo-grafikai/', generatedAt: '2026-11-21T22:49:48+00:00' },
      ]);
    } finally {
      files['kauno-r/schedule.json'] = before;
      files['kauno-r/addresses/akademijos.json'] = addressesBefore;
    }
  });
});

describe('an address of Kaišiadorių r. saved from the Kauno švara data', () => {
  // Kaišiadorių r. left that data on 24 November 2026; its address files are 404 since.
  const gedimino: KaunoAddress = {
    eldership: 'kaisiadoriu-miesto',
    eldershipName: 'Kaišiadorių miesto sen.',
    town: 'Kaišiadorių m.',
    street: 'Gedimino g.',
    house: '5',
  };
  const gudiena: KaunoAddress = {
    eldership: 'kaisiadoriu-apylinkes',
    eldershipName: 'Kaišiadorių apylinkės sen.',
    town: 'Gudienos k.',
    street: '',
    house: '12',
  };
  // Kruonis k. has no schedule of SĮ „Kaišiadorių paslaugos“, and the city without a street could
  // be anywhere in it.
  const kruonis: KaunoAddress = { eldership: 'kruonio', eldershipName: 'Kruonio sen.', town: 'Kruonio k.', street: '', house: '3' };
  const noStreet: KaunoAddress = { ...gedimino, street: '', house: '' };
  const oldDates = (address: KaunoAddress) => ({
    key: kaunoKey(address),
    areas: [{ id: 'kauno-household', kind: 'household' as const, name: 'kas 14 dienų', dates: ['2026-12-02'], current: true }],
    generatedAt: '2026-11-23T04:20:00Z',
  });
  const region: ScheduleData = {
    ...data,
    providers: [{ id: 'kaisiadorys', name: 'SĮ „Kaišiadorių paslaugos“', url: 'https://www.kaisiadoriupaslaugos.lt/grafikai/' }],
    areas: [
      { id: 'h-k', kind: 'household', name: 'Kaišiadorių m.', dates: ['2026-12-03'], provider: 'kaisiadorys' },
      { id: 'h-g', kind: 'household', name: 'Gudienos k.', dates: ['2026-12-04'], provider: 'kaisiadorys' },
    ],
    locations: [
      {
        id: 'g16843',
        name: 'Kaišiadorys',
        type: 'm.',
        district: 'Kaišiadorių miesto',
        provider: 'kaisiadorys',
        streets: [['s1433022', 'Gedimino g.']],
        schedule: { household: { area: 'h-k' } },
      },
      { id: 'g15546', name: 'Gudiena', type: 'k.', district: 'Kaišiadorių apylinkės', provider: 'kaisiadorys', schedule: { household: { area: 'h-g' } } },
      { id: 'g18472', name: 'Kruonis', type: 'k.', district: 'Kruonio', provider: 'kaisiadorys' },
    ],
  };
  const kauno = { ...saved, town: 'Akademijos mstl.' };
  const custom = { household: { every: 2, unit: 'week' as const, start: '2026-12-01' } };

  beforeEach(() => {
    files['regions.json'] = {
      schemaVersion: 1,
      regions: [{ path: 'kaisiadoriu-r/', kind: 'settlements', files: ['schedule.json', 'addresses.json'], providers: ['kaisiadorys'] }],
    };
    files['kaisiadoriu-r/schedule.json'] = region;
    useSchedule.setState({
      data: { ...data, personals: [gedimino, gudiena, kruonis, noStreet, kauno].map(oldDates) },
      etag: undefined,
      regions: undefined,
      index: undefined,
    });
    useSettings.setState({
      place: { kauno: gedimino, choices: { green: null, packaging: 'kauno-packaging' }, custom },
      placeId: 'home',
      otherPlaces: [
        { id: 'summer', name: 'Vasarnamis', place: { kauno: gudiena, choices: {} } },
        { id: 'farm', place: { kauno: kruonis, choices: { glass: null } } },
        { id: 'city', place: { kauno: noStreet, choices: {} } },
        { id: 'kauno', place: { kauno, choices: {} } },
      ],
    });
  });
  afterEach(() => {
    delete files['regions.json'];
    delete files['kaisiadoriu-r/schedule.json'];
  });

  const places = () => Object.fromEntries(allPlaces(useSettings.getState()).map((p) => [p.id, p]));
  const keys = () => personalsOf(useSchedule.getState().data).map((p) => p.key);

  it('moves to its place of SĮ „Kaišiadorių paslaugos“, keeping its id, name and settings', async () => {
    expect(await useSchedule.getState().refresh()).toBe(true);
    const { home, summer } = places();
    // Reminders and the widget follow the place by its id; own schedules and "I don't have it" stay.
    expect(home).toEqual({ id: 'home', place: { locationId: 'g16843', street: 's1433022', choices: { green: null }, custom } });
    expect(summer).toEqual({ id: 'summer', name: 'Vasarnamis', place: { locationId: 'g15546', choices: {} } });
    const today = '2026-11-29';
    const resolved = resolvePlace(useSchedule.getState().data, home.place, today);
    expect(resolved.location?.name).toBe('Kaišiadorys');
    expect(resolved.kinds.household).toMatchObject({ status: 'ok', custom: true });
    expect(resolved.kinds.green).toEqual({ status: 'none', skipped: true });
    expect(resolvePlace(useSchedule.getState().data, summer.place, today).areas.map((area) => area.id)).toEqual(['h-g']);
    // Their old dates go; those of the addresses that stay are kept.
    expect(keys()).toEqual([kaunoKey(kruonis), kaunoKey(noStreet), kaunoKey(kauno)]);
  });

  it('stays, with its old dates, when it has no single place there, and home asks to choose it again', async () => {
    await useSchedule.getState().refresh();
    const { farm, city } = places();
    expect(farm.place).toEqual({ kauno: kruonis, choices: { glass: null } });
    expect(city.place).toEqual({ kauno: noStreet, choices: {} });
    const now = useSchedule.getState().data;
    expect(kaisiadorysMove(now, kruonis)).toEqual({ status: 'choose' });
    expect(kaisiadorysMove(now, noStreet)).toEqual({ status: 'choose' });
    expect(personalsOf(now).find((p) => p.key === kaunoKey(kruonis))).toEqual(oldDates(kruonis));
  });

  it('leaves a Kauno r. address as it is', async () => {
    await useSchedule.getState().refresh();
    expect(places().kauno.place).toEqual({ kauno, choices: {} });
    expect(personalsOf(useSchedule.getState().data).find((p) => p.key === kaunoKey(kauno))?.areas).toEqual([
      expect.objectContaining({ kind: 'household', dates: ['2026-11-25'] }),
    ]);
  });

  it('does not download the address files of Kaišiadorių r. any more', async () => {
    await useSchedule.getState().refresh();
    const urls = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url));
    expect(urls.filter((url) => url.includes('kauno-r/addresses/'))).toEqual([expect.stringContaining('/akademijos.json')]);
  });

  it('waits for the new data when it cannot be downloaded, and moves on a later refresh', async () => {
    delete files['kaisiadoriu-r/schedule.json'];
    await useSchedule.getState().refresh();
    expect(places().home.place).toEqual(expect.objectContaining({ kauno: gedimino }));
    expect(kaisiadorysMove(useSchedule.getState().data, gedimino)).toEqual({ status: 'wait' });
    files['kaisiadoriu-r/schedule.json'] = region;
    await useSchedule.getState().refresh();
    expect(places().home.place).toEqual(expect.objectContaining({ locationId: 'g16843', street: 's1433022' }));
  });

  it('is moved once: another refresh changes nothing', async () => {
    await useSchedule.getState().refresh();
    const settings = allPlaces(useSettings.getState());
    const personals = keys();
    await useSchedule.getState().refresh();
    expect(allPlaces(useSettings.getState())).toEqual(settings);
    expect(keys()).toEqual(personals);
  });
});
