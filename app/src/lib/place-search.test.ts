import { type KaunoIndex, kaunoTowns, municipalityOf } from './kauno';
import { type FoundPlace, searchPlaces } from './place-search';
import type { Location, Provider } from './schedule';

const place = (id: string, name: string, type: string, district: string, more: Partial<Location> = {}): Location => ({
  id,
  name,
  type,
  district,
  ...more,
});

// As the data names them: the municipality on the company, or on the place of one with several.
const providers: Provider[] = [
  { id: 'nemencine', name: 'NK', url: '', municipality: 'Vilniaus r.' },
  { id: 'silale', name: 'ŠK', url: '', municipality: 'Šilalės r.' },
  { id: 'telsiai', name: 'TK', url: '', municipality: 'Telšių r.' },
  { id: 'alytus', name: 'ARATC', url: '' },
  { id: 'kazluruda', name: 'KRK', url: '', municipality: 'Kazlų Rūdos sav.' },
];
const locations: Location[] = [
  place('riese', 'Riešė', 'k.', 'Avižienių'),
  place('riese-vs', 'Riešė', 'vs.', 'Sudervės'),
  place('didzioji', 'Didžioji Riešė', 'mstl.', 'Riešės'),
  place('gulbinai', 'Didieji Gulbinai', 'k.', 'Riešės'),
  place('bajorai', 'Bajorai', 'k.', 'Avižienių'),
  place('bajoriskes', 'Bajoriškės', 'k.', 'Avižienių'),
  place('airenai', 'Airėnai', 'k.', 'Dūkštų'),
  place('airenai-1', 'Airėnai I', 'k.', 'Dūkštų'),
  place('kelias', 'Ašmenos Kelias', 'k.', 'Medininkų'),
  place('upyna-s', 'Upyna', 'k.', 'Upynos', { provider: 'silale' }),
  place('upyna-m', 'Upyna', 'mstl.', 'Upynos', { provider: 'silale' }),
  place('silale', 'Šilalė', 'm.', 'Šilalės miesto', { provider: 'silale' }),
  place('kiaukai', 'Kiaukai', 'k.', 'Upynos', { provider: 'silale' }),
  place('upyna-t', 'Upyna', 'k.', 'Upynos', { provider: 'telsiai' }),
  place('telsiai', 'Telšiai', 'm.', 'Telšių miesto', { provider: 'telsiai' }),
  place('gudeliai-a', 'Gudeliai', 'k.', 'Krokialaukio', { provider: 'alytus', municipality: 'Alytaus r.' }),
  place('gudeliai-v', 'Gudeliai', 'k.', 'Merkinės', { provider: 'alytus', municipality: 'Varėnos r.' }),
  place('jankai', 'Jankai', 'k.', 'Jankų', { provider: 'kazluruda' }),
  place('sakiai', 'Šakiai', 'k.', 'Šakių', { provider: 'kazluruda' }),
  place('sakiai-2', 'Šakiai', 'k.', 'Jankų', { provider: 'kazluruda' }),
];
const data = { locations, providers };

const key = ({ location, kauno }: FoundPlace) => location?.id ?? kauno?.town;
const search = (query: string, towns = kaunoTowns({ elderships: [] } as unknown as KaunoIndex)) => searchPlaces(data, towns, query);
/** The ids of the places found and the street, for one comparison. */
const read = (query: string) => {
  const { places, street } = search(query);
  return [places.map(key), street];
};
const ids = (query: string) => search(query).places.map(key);

describe('a place written as in an address', () => {
  it('is found by another form of its name', () => {
    expect(ids('Bajorų k.')[0]).toBe('bajorai');
    expect(ids('Bajorai')).toEqual(['bajorai']);
    expect(ids('bajoruose')).toEqual(['bajorai']);
    expect(ids('Didžiosios Riešės mstl.')[0]).toBe('didzioji');
    // The name itself first, then the places of the eldership named after it.
    expect(ids('Riešės k.')).toEqual(['riese', 'riese-vs', 'gulbinai', 'didzioji']);
  });

  it('is found with its municipality, which narrows the list', () => {
    expect(ids('Upyna')).toEqual(['upyna-s', 'upyna-m', 'upyna-t']);
    expect(ids('Upyna, Šilalės r.')).toEqual(['upyna-s', 'upyna-m']);
    expect(ids('Upynos k., Šilalės r.')).toEqual(['upyna-s', 'upyna-m', 'kiaukai']);
    expect(ids('Upyna, Telšių r.')).toEqual(['upyna-t']);
    expect(ids('Upynos k., Upynos sen., Telšių r. sav.')).toEqual(['upyna-t']);
    expect(ids('Upyna Telšiai')).toEqual(['upyna-t']);
    expect(ids('Gudeliai, Varėnos rajonas')).toEqual(['gudeliai-v']);
    expect(ids('Vilniaus r.')).toContain('bajorai');
    expect(ids('Jankai, Kazlų Rūdos sav.')).toEqual(['jankai']);
  });

  it('is found with its eldership', () => {
    expect(ids('Gudeliai, Krokialaukio sen.')).toEqual(['gudeliai-a']);
    expect(ids('Gudeliai Merkinės seniūnija')).toEqual(['gudeliai-v']);
    expect(ids('Gudeliai Krokialaukis')).toEqual(['gudeliai-a']);
    expect(ids('Šakiai')).toEqual(['sakiai', 'sakiai-2']);
    expect(ids('Šakiai Šakių')).toEqual(['sakiai']);
  });

  it('is not lost because of a municipality or an eldership it is not in', () => {
    // One no place is in, one it isn't in, and data that doesn't say yet.
    expect(ids('Gudeliai, Klaipėdos r.')).toEqual(['gudeliai-a', 'gudeliai-v']);
    // None of their words is a street.
    expect(search('Gudeliai, Klaipėdos r.').street).toBeUndefined();
    expect(search('Gudeliai, Kazlų Rūdos sav.').street).toBeUndefined();
    expect(ids('Gudeliai, Telšių r.')).toEqual(['gudeliai-a', 'gudeliai-v']);
    expect(ids('Gudeliai, Upynos sen., Alytaus r.')).toEqual(['gudeliai-a']);
    expect(ids('Gudeliai, Merkinės sen., Telšių r.')).toEqual(['gudeliai-v']);
    const older = { locations: locations.map(({ municipality: _, ...rest }) => rest) };
    expect(searchPlaces(older, [], 'Upyna, Šilalės r.').places.map(key)).toEqual(['upyna-s', 'upyna-m', 'upyna-t']);
  });

  it('lists the places of a municipality or an eldership, the one it is named after first', () => {
    expect(ids('Šilalės r.')).toEqual(['silale', 'kiaukai', 'upyna-s', 'upyna-m']);
    expect(ids('Riešės sen.')).toEqual(['gulbinai', 'didzioji']);
  });

  it('puts the type typed first among the places of that name', () => {
    expect(ids('Upynos mstl., Šilalės r.')).toEqual(['upyna-m', 'upyna-s', 'kiaukai']);
    expect(ids('Riešė vs.').slice(0, 2)).toEqual(['riese-vs', 'riese']);
  });

  it('puts the type typed before the spelling of the data', () => {
    // The Kauno r. data has the village in the genitive; the town is Šakiai.
    const towns = kaunoTowns({ elderships: [{ id: 'd', name: 'Domeikavos sen.', towns: ['Šakių k.'] }] } as unknown as KaunoIndex);
    const town = { locations: [...locations, place('town', 'Šakiai', 'm.', 'Šakių')] };
    expect(searchPlaces(town, towns, 'Šakių m.').places.map(key).slice(0, 2)).toEqual(['town', 'Šakių k.']);
    expect(searchPlaces(town, towns, 'Šakių k.').places.map(key)[0]).toBe('Šakių k.');
    const alike = { locations: [place('village', 'Rokiškio', 'k.', 'Juodupės'), place('town', 'Rokiškis', 'm.', 'Rokiškio miesto')] };
    expect(searchPlaces(alike, [], 'Rokiškio m.').places.map(key)).toEqual(['town', 'village']);
  });

  it('puts the name with the diacritics typed first', () => {
    const alike = { locations: [place('s', 'Sakiškės', 'k.', 'Bezdonių'), place('š', 'Šakiškės', 'k.', 'Medininkų')] };
    const found = (query: string) => searchPlaces(alike, [], query).places.map(key);
    expect(found('Šakiškės')).toEqual(['š', 's']);
    expect(found('Šakiškių k.')).toEqual(['š', 's']);
    expect(found('Sakiškės')).toEqual(['s', 'š']);
    expect(found('sakiskes')).toEqual(['s', 'š']);
  });

  it('is not in the district when the city is typed', () => {
    const { places, parts } = search('Sodų g. 5, Vilniaus m. sav.');
    expect([places, parts]).toEqual([[], ['vilniaus m sav']]);
    expect(search('Bagotoji, Kazlų Rūdos m. sav.').places).toEqual([]);
    expect(ids('Jankai, Kazlų Rūdos m. sav.')).toEqual(['jankai']);
  });

  it('can have a name with a word that otherwise names a street', () => {
    expect(read('Ašmenos Kelias')).toEqual([['kelias'], undefined]);
    expect(ids('Ašmenos kelio k.')).toEqual(['kelias']);
  });
});

describe('a street typed with the place', () => {
  it.each([
    ['Riešė, Sodų g.', 'Sodų g.'],
    ['Riešė, Sodų g. 5-12', 'Sodų g.'],
    ['Sodų g. 5, Riešė', 'Sodų g.'],
    ['Riešės k., Avižienių sen., Vilniaus r., Sodų g. 5', 'Sodų g.'],
    ['Sodų gatvė 5, Riešės k., LT-14265 Vilniaus r. sav.', 'Sodų gatvė'],
    ['Riešė Sodų g.', 'Sodų g.'],
    ['Sodų g. 5, Riešė 14265 Vilniaus r. sav., Lithuania', 'Sodų g.'],
    ['Riešė, Sodų 5', 'Sodų'],
    ['Riešė, Avižienių 5', 'Avižienių'],
    ['Riešė A. Smetonos', 'A. Smetonos'],
    ['Riešė Sodų g. 5 B', 'Sodų g.'],
    ['Riešė Sodų g. 5 bt. 3', 'Sodų g.'],
    ['Riešė, Sodų g. 5 bt. 3', 'Sodų g.'],
    ['Riešė, Sodų g. Nr. 5', 'Sodų g.'],
    ['Riešė Sodų g. 5, Lietuva', 'Sodų g.'],
    ['Riešė, Vytauto Didžiojo g. 5, Lietuva', 'Vytauto Didžiojo g.'],
    ['Riešė Krantinės g. 5', 'Krantinės g.'],
    ['Riešė, Sodų gatvė', 'Sodų gatvė'],
    ['Riešė Sodų', 'Sodų'],
    ['Riešė J. Basanavičiaus g. 5', 'J. Basanavičiaus g.'],
    ['Riešė Vytauto Didžiojo g. 3', 'Vytauto Didžiojo g.'],
    ['Riešė, Laisvės a.', 'Laisvės a.'],
  ])('%s: the place, and %s for the street step', (query, street) => {
    const found = search(query);
    expect(key(found.places[0])).toBe('riese');
    expect(found.street).toBe(street);
    // Only places of that name, not the others of Riešės sen.
    expect(found.places.map(key)).not.toContain('gulbinai');
  });

  it('is not the number of a village', () => {
    expect(read('Airėnai I Sodų g. 5')).toEqual([['airenai-1'], 'Sodų g.']);
    for (const street of ['V. Kudirkos g.', 'V Kudirkos g.', 'R. Kalantos g.'])
      expect(read(`Telšiai ${street}`)).toEqual([['telsiai'], street]);
  });

  it('is not one for a house number or a letter still being typed', () => {
    expect(ids('Riešė 5')).toEqual(ids('Riešė'));
    expect(search('Riešė 5').street).toBeUndefined();
    expect(search('Riešė g').street).toBeUndefined();
    expect(ids('Riešė g')).toEqual(['gulbinai']);
    // "al" is also the start of a name, until something follows it.
    const alksnenai = [...locations, place('al', 'Naujieji Alksnėnai', 'k.', 'Sangrūdos')];
    expect(searchPlaces({ locations: alksnenai }, [], 'Naujieji Al').places.map(key)).toEqual(['al']);
  });

  it('keeps the place on top while the street is typed after a comma', () => {
    expect(read('Riešė, d')).toEqual([['riese', 'riese-vs', 'gulbinai', 'didzioji'], 'd']);
    expect(ids('Riešė, did').slice(0, 2)).toEqual(['riese', 'riese-vs']);
    expect(ids('Upyna, kiau')[0]).toBe('upyna-s');
    // "Juod" is a form of Juodžiai too, but still being typed.
    const juodziai = [...locations, place('juodziai', 'Juodžiai', 'k.', 'Riešės')];
    expect(searchPlaces({ locations: juodziai }, [], 'Riešė, juod').places.map(key)).toEqual(['riese', 'riese-vs', 'juodziai']);
    // An eldership or a municipality after it narrows the list as before.
    expect(ids('Upyna, Telšiai')).toEqual(['upyna-t']);
  });

  it('puts the place that has the street first among those of one name', () => {
    const towns = [
      place('1', 'Mažeikiai', 'k.', 'Mickūnų'),
      place('2', 'Mažeikiai', 'k.', 'Obelių', { streets: [['s', 'Sodų g.']] }),
      place('3', 'Mažeikiai', 'k.', 'Mažeikių', { streets: [['l', 'Laisvės g.']] }),
    ];
    const found = (query: string) => searchPlaces({ locations: towns }, [], query).places.map(key);
    expect(found('Mažeikiai, Laisvės g. 5')).toEqual(['3', '1', '2']);
    expect(found('Mažeikiai')).toEqual(['1', '2', '3']);
  });

  it('goes with a name that is not finished', () => {
    for (const query of ['Bajo, Sodų g.', 'Bajo Sodų g. 5 B', 'Bajo Sodų g. 5 bt.', 'Bajo Sodų g. Nr. 5'])
      expect(read(query)).toEqual([['bajorai', 'bajoriskes'], 'Sodų g.']);
  });

  it('finds nothing without a place', () => {
    expect(search('Sodų g. 5')).toEqual({ places: [], parts: [] });
    expect(search(' , ')).toEqual({ places: [], parts: [] });
  });
});

describe('a name being typed', () => {
  it('finds names without diacritics, those that start with it first', () => {
    expect(ids('ries')).toEqual(['riese', 'riese-vs', 'gulbinai', 'didzioji']);
    expect(ids('')).toEqual([]);
  });

  it('is not cut at the first letter of its second word', () => {
    const mazoji = [place('1', 'Mažoji', 'k.', 'Upynos'), place('2', 'Mažoji Kuosinė', 'k.', 'Upynos'), place('3', 'Mažoji Riešė', 'k.', 'Upynos')];
    const found = (query: string) => searchPlaces({ locations: mazoji }, [], query).places.map(key);
    expect(found('Mažoji k')[0]).toBe('2');
    expect(found('Mažoji r')).toEqual(['3']);
    expect(found('Mažoji k.')[0]).toBe('1');
  });

  it('puts the name with more of the words typed first', () => {
    const buda = [place('1', 'Būda', 'k.', 'Trakų miesto'), place('2', 'Būda I', 'k.', 'Trakų miesto')];
    const found = (query: string) => searchPlaces({ locations: buda }, [], query).places.map(key);
    expect(found('Būda I Trakų')[0]).toBe('2');
    expect(found('Būda I, Trakų sen.')[0]).toBe('2');
  });

  it('puts the names that start with it before another form of it', () => {
    // "Kala" is also a form of "Kalai", but more likely the start of "Kaladė".
    const kala = [place('1', 'Kalai', 'k.', 'Upynos'), place('2', 'Kaladė', 'k.', 'Upynos')];
    const found = (query: string) => searchPlaces({ locations: kala }, [], query).places.map(key);
    expect(found('kala')).toEqual(['2', '1']);
    expect(found('kala ')).toEqual(['1', '2']);
  });

  it('finds a town by its eldership and type, as in "Marijampolės m."', () => {
    const towns = [
      place('m1', 'Marijampolė', 'm.', 'Marijampolės miesto'),
      place('m2', 'Marijampolė', 'k.', 'Viekšnių'),
      place('m3', 'Mokolai', 'k.', 'Marijampolės miesto'),
    ];
    const found = (query: string) => searchPlaces({ locations: towns }, [], query).places.map(key);
    expect(found('Marijampolės m.')).toEqual(['m1', 'm2', 'm3']);
    expect(found('Marijampolė')).toEqual(['m1', 'm2', 'm3']);
  });

  it('searches the places and the municipalities of newer data, not the ones it sorted before', () => {
    expect(ids('Upyna, Telšių r.')).toEqual(['upyna-t']);
    const newer = [...locations, place('new', 'Upynėlė', 'k.', 'Upynos', { provider: 'telsiai' })];
    expect(searchPlaces({ locations: newer, providers }, [], 'upyn').places.map(key)).toContain('new');
    const renamed = providers.map((p) => (p.id === 'telsiai' ? { ...p, municipality: 'Plungės r.' } : p));
    expect(searchPlaces({ locations, providers: renamed }, [], 'Upyna, Plungės r.').places.map(key)).toEqual(['upyna-t']);
  });
});

describe('the towns of the Kauno švara data', () => {
  // As kauno-r/schedule.json writes them: genitive and type, and the register's name.
  const towns = kaunoTowns({
    elderships: [
      { id: 'akademijos', name: 'Akademijos sen.', towns: ['Akademijos mstl.'], registerNames: { 'Akademijos mstl.': 'Akademija' } },
      {
        id: 'babtu',
        name: 'Babtų sen.',
        towns: ['Babtų k.', 'Babtų mstl.', 'Muniškių k.'],
        registerNames: { 'Babtų k.': 'Babtai', 'Babtų mstl.': 'Babtai', 'Muniškių k.': 'Muniškiai' },
      },
      { id: 'uzliedziu', name: 'Užliedžių sen.', towns: ['Kauno raj.', 'Romainių k.'], registerNames: { 'Romainių k.': 'Romainiai' } },
      { id: 'ringaudu', name: 'Ringaudų sen.', towns: ['Akmenio k.', 'Karkiškių k.', 'Ringaudų k.'], registerNames: { 'Akmenio k.': 'Akmuo' } },
      { id: 'ziezmariu', name: 'Žiežmarių sen.', municipality: 'Kaišiadorių r.', towns: ['Žiežmarių mstl.'] },
    ],
  } as unknown as KaunoIndex);
  const found = (query: string) => search(query, towns).places.map(key);

  it('are found by town or eldership, without diacritics', () => {
    expect(found('karkisk')).toEqual(['Karkiškių k.']);
    expect(found('ringaud')).toEqual(['Ringaudų k.', 'Akmenio k.', 'Karkiškių k.']);
    expect(found('muniskiai babtu')).toEqual(['Muniškių k.']);
  });

  it('are found by their name in the Address Register, or without it by another form', () => {
    expect(found('Akademija')).toEqual(['Akademijos mstl.']);
    expect(found('akademij')).toEqual(['Akademijos mstl.']);
    expect(found('Akmuo')).toEqual(['Akmenio k.']);
    expect(found('babt')).toEqual(['Babtų k.', 'Babtų mstl.', 'Muniškių k.']);
    expect(found('Babtų mstl.')[0]).toBe('Babtų mstl.');
    expect(found('romainiai')).toEqual(['Romainių k.']);
    expect(found('Karkiškės')).toEqual(['Karkiškių k.']);
  });

  it('are found with their municipality and a street, after the other places', () => {
    expect(found('Akademija, Kauno r.')).toEqual(['Akademijos mstl.']);
    expect(found('Žiežmariai, Kaišiadorių r.')).toEqual(['Žiežmarių mstl.']);
    expect(search('Ringaudai, Ganyklų g. 2', towns)).toMatchObject({ places: [{ kauno: { town: 'Ringaudų k.' } }], street: 'Ganyklų g.' });
    expect(municipalityOf(search('Žiežmariai', towns).places[0].kauno!)).toBe('Kaišiadorių r.');
  });
});
