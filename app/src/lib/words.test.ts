import { hasWord, isForm, normalizeForSearch, searchLabels, searchWord, wordsOf } from './words';

const same = (a: string, b: string) => isForm(normalizeForSearch(b), searchWord(normalizeForSearch(a)));

describe('the forms of a name', () => {
  it.each([
    ['Bajorai', 'Bajorų'],
    ['Riešė', 'Riešės'],
    ['Riešė', 'Riešėje'],
    ['Vilnius', 'Vilniaus'],
    ['Telšiai', 'Telšių'],
    ['Naujoji', 'Naujosios'],
    ['Didieji', 'Didžiųjų'],
    ['Pagojė', 'Pagojės'],
    ['Kietis', 'Kiečio'],
    ['Pagojis', 'Pagojo'],
    ['Yliai', 'Ylių'],
    ['Žaliasis', 'Žaliojo'],
    ['Auksūdys', 'Auksūdžio'],
  ])('%s and %s are one name', (a, b) => {
    expect(same(a, b)).toBe(true);
    expect(same(b, a)).toBe(true);
  });

  it.each([
    ['Bajorai', 'Bajoriškės'],
    ['Riešė', 'Riešketai'],
    ['Kalnai', 'Kalnėnai'],
    ['III', 'II'],
    ['Mažoji', 'Mažiai'],
    ['Naujieji', 'Naujiai'],
  ])('%s and %s are not', (a, b) => expect(same(a, b)).toBe(false));

  it('is looked for as typed too, also inside a word', () => {
    expect(hasWord('zakarkiskes k.', searchWord('karkisk'))).toBe(true);
    expect(hasWord('bajoriskes', searchWord('bajoru'))).toBe(false);
  });
});

it('splits a text at spaces, commas and full stops', () => {
  expect(wordsOf('Riešės k.,Sodų g.5 „Atžalynas-2“')).toEqual(['rieses', 'k', 'sodu', 'g', '5', 'atzalynas-2']);
});

describe('the search of streets', () => {
  const streets = ['J. Basanavičiaus g.', 'Sodų g.', 'Sodų skg.', 'Vasario 16-osios g.', 'Žibuoklių 2-oji g.', 'SB „Atžalynas-2“'];
  it.each([
    ['', streets],
    ['sod', ['Sodų g.', 'Sodų skg.']],
    ['Sodų g.', ['Sodų g.', 'Sodų skg.']],
    ['Sodų skg.', ['Sodų skg.']],
    ['Sodų gatvė 5', ['Sodų g.', 'Sodų skg.']],
    ['J.Basanavičiaus', ['J. Basanavičiaus g.']],
    ['Basanavičius', ['J. Basanavičiaus g.']],
    ['16 osios', ['Vasario 16-osios g.']],
    ['atzalynas', ['SB „Atžalynas-2“']],
    ['Ganyklų g.', []],
    ['5', []],
  ])('%s', (query, found) => expect(searchLabels(streets, query)).toEqual(found));

  it('searches house numbers too', () => {
    expect(searchLabels(['1', '12', '2A'], '1')).toEqual(['1', '12']);
    expect(searchLabels(['2', '2A', '2E'], '2a')).toEqual(['2A']);
  });
});
