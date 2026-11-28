import { KAISIADORYS_SOURCE_PAGE_URL } from './config';
import { isKaisiadorysAddress, kaisiadorysMove, kaisiadorysPlace, kaisiadorysProvider } from './kaisiadorys';
import moves from './kaisiadorys-moves.json';
import type { KaunoAddress } from './kauno';
import type { ScheduleData } from './schedule';

const address = (eldership: string, eldershipName: string, town: string, street = '', house = ''): KaunoAddress => ({
  eldership,
  eldershipName,
  town,
  street,
  house,
});

const provider = {
  id: 'kaisiadorys',
  name: 'SĮ „Kaišiadorių paslaugos“',
  url: 'https://www.kaisiadoriupaslaugos.lt/x/',
};
// Places with a mixed waste schedule; `bare` ones are listed without any (as 114 of 391 are).
const data = (locations: string[], bare: string[] = []): ScheduleData => ({
  schemaVersion: 1,
  generatedAt: '',
  source: '',
  coverage: {},
  areas: [],
  providers: [provider],
  locations: [
    ...locations.map((id) => ({ id, name: id, type: 'k.', district: '', provider: 'kaisiadorys', schedule: { household: { area: 'h' } } })),
    ...bare.map((id) => ({ id, name: id, type: 'k.', district: '', provider: 'kaisiadorys' })),
  ],
});

describe('the place of an old Kaišiadorių r. address', () => {
  it('is the settlement of a village, whatever its street and house', () => {
    const gudiena = address('kaisiadoriu-apylinkes', 'Kaišiadorių apylinkės sen.', 'Gudienos k.', 'Liepų g.', '3');
    expect(kaisiadorysPlace(gudiena)).toEqual({ locationId: 'g15546' });
    expect(kaisiadorysPlace({ ...gudiena, street: '', house: '7' })).toEqual({ locationId: 'g15546' });
  });

  it('is a street of Kaišiadorys, also one the old file wrote without its initial', () => {
    const city = (street: string) =>
      address('kaisiadoriu-miesto', 'Kaišiadorių miesto sen.', 'Kaišiadorių m.', street, '1');
    expect(kaisiadorysPlace(city('Gedimino g.'))).toEqual({ locationId: 'g16843', street: 's1433022' });
    expect(kaisiadorysPlace(city('Kudirkos g.'))).toEqual({ locationId: 'g16843', street: 's1306112' });
    // An address of the city without a street could be anywhere in it.
    expect(kaisiadorysPlace(city(''))).toBeUndefined();
  });

  it('is Pravieniškės for the villages the register merged into it', () => {
    for (const town of ['Pravieniškės I k.', 'Pravieniškių I k.', 'Pravieniškės II k.', 'Pravieniškių II k.']) {
      expect(kaisiadorysPlace(address('pravieniskiu', 'Pravieniškių sen.', town, 'Miško g.', '2'))).toEqual({
        locationId: 'g77839',
      });
    }
  });

  it('is the one of two settlements of a name that has the street', () => {
    const zasliai = (street: string) => address('zasliu', 'Žaslių sen.', 'Žasliai', street, '1');
    expect(kaisiadorysPlace(zasliai('Vilniaus g.'))).toEqual({ locationId: 'g31672' });
    expect(kaisiadorysPlace(zasliai('Baruolių g.'))).toBeUndefined();
  });

  it('is none for a settlement that has no schedule of the new company', () => {
    expect(kaisiadorysPlace(address('kruonio', 'Kruonio sen.', 'Kruonio k.', 'Vilniaus g.', '1'))).toBeUndefined();
  });

  it('is never asked for a Kauno r. address', () => {
    const kauno = address('akademijos', 'Akademijos sen.', 'Akademijos mstl.', 'Vynuogyno g.', '9');
    expect(isKaisiadorysAddress(kauno)).toBe(false);
    expect(kaisiadorysMove(data([]), kauno)).toBeUndefined();
  });

  it('comes from a table of old towns and streets of the 11 elderships only', () => {
    const table = moves as Record<string, string>;
    expect(Object.keys(table)).toHaveLength(414);
    for (const [key, target] of Object.entries(table)) {
      const [eldership] = key.split('|');
      expect(isKaisiadorysAddress(address(eldership, '', ''))).toBe(true);
      expect(target).toMatch(/^g\d+(\|s\d+)?$/);
    }
  });
});

describe('moving an old Kaišiadorių r. address', () => {
  const gudiena = address('kaisiadoriu-apylinkes', 'Kaišiadorių apylinkės sen.', 'Gudienos k.', 'Liepų g.', '3');
  const kruonis = address('kruonio', 'Kruonio sen.', 'Kruonio k.', 'Vilniaus g.', '1');

  it('moves it once its place is on the phone', () => {
    expect(kaisiadorysMove(data(['g15546']), gudiena)).toEqual({ status: 'move', locationId: 'g15546' });
  });

  it('waits while the new data is not on the phone', () => {
    expect(kaisiadorysMove(null, gudiena)).toEqual({ status: 'wait' });
    expect(kaisiadorysMove({ ...data([]), providers: [] }, gudiena)).toEqual({ status: 'wait' });
  });

  it('asks to choose the place again when it has none, or the data no longer has it', () => {
    expect(kaisiadorysMove(null, kruonis)).toEqual({ status: 'choose' });
    expect(kaisiadorysMove(data(['g15546']), kruonis)).toEqual({ status: 'choose' });
    expect(kaisiadorysMove(data(['g16843']), gudiena)).toEqual({ status: 'choose' });
  });

  it('asks to choose the place again when the data lists its place without any schedule', () => {
    expect(kaisiadorysMove(data([], ['g15546']), gudiena)).toEqual({ status: 'choose' });
    expect(kaisiadorysMove({ ...data([]), locations: [{ id: 'g15546', name: 'Gudiena', type: 'k.', district: '', provider: 'kaisiadorys', schedule: {} }] }, gudiena)).toEqual({ status: 'choose' });
  });
});

describe('the company of Kaišiadorių r.', () => {
  it('is the one the data lists, or its name and page as written here', () => {
    expect(kaisiadorysProvider(data([]))).toEqual(provider);
    expect(kaisiadorysProvider(null)).toEqual({
      id: 'kaisiadorys',
      name: 'SĮ „Kaišiadorių paslaugos“',
      url: KAISIADORYS_SOURCE_PAGE_URL,
    });
  });
});
