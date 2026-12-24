/** Lithuanian words in searches: people write a place as in an address, not as a dictionary does. */

/** Lower-case and strip diacritics so "rieses" finds "Riešės". */
export function normalizeForSearch(text: string): string {
  return text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

/** What a word is made of: not the spaces, commas, full stops, brackets and quotes around it. */
export const WORD = /[^\s.,;:()/"'„“”]+/gu;

/** The words of a text, as normalizeForSearch writes them: "J.Basanavičiaus g." -> j, basanaviciaus, g. */
export const wordsOf = (text: string): string[] => normalizeForSearch(text).match(WORD) ?? [];

/** A house number, with its letter and flat, or a postcode: "5", "5A", "47-6", "LT-14265". */
export const HOUSE_NUMBER = /^(\d+[a-z]?(-\d+[a-z]?)?|lt-?\d+)$/;
export const POSTCODE = /^(lt-?\d+|\d{5})$/;

const setOf = (words: string) => new Set(words.split(' '));
/** What a house number or a flat is called: "Nr. 5", "5 bt. 3", "5 korp. 2". */
export const HOUSE_WORDS = setOf('nr namas bt but butas kab korp korpusas');

/** What a settlement is called after its name, as typed -> as the data writes it, without the full stop. */
export const SETTLEMENT_TYPES: ReadonlyMap<string, string> = new Map(
  Object.entries({
    k: 'k km kaimas kaimo kaime',
    vs: 'vs viensedis viensedzio viensedyje',
    mstl: 'mst mstl miestelis miestelio miestelyje',
    m: 'm miestas miesto mieste',
  }).flatMap(([type, words]) => words.split(' ').map((word) => [word, type] as const)),
);
/** What follows the name of a municipality ("Šilalės r.") and of an eldership ("Upynos sen."). */
export const MUNICIPALITY_WORDS = setOf('r raj rajonas rajono rajone sav savivaldybe savivaldybes savivaldybeje');
export const ELDERSHIP_WORDS = setOf('sen seniunija seniunijos seniunijoje');
/** What a street is called after its name: "g.", "gatvė", "skg.". */
export const STREET_WORDS = setOf(
  'g gatve gatves gatveje a aikste aikstes al aleja alejos aklg akligatvis akligatvio aplinkl aplinkkelis aplinkkelio ' +
    'kel kelias kelio krant krantine krantines pl plentas plento pr prosp prospektas prospekto skg skersgatvis ' +
    'skersgatvio skv skveras skvero tak takas tako',
);

/** Whether a word says what the word before it is, and nothing by itself. */
export const isMarker = (word: string) =>
  SETTLEMENT_TYPES.has(word) || MUNICIPALITY_WORDS.has(word) || ELDERSHIP_WORDS.has(word) || STREET_WORDS.has(word);

/**
 * The endings of a name, without diacritics, as the register has it, in an address and in "where?":
 * Bajorai, Bajorų, Bajoruose; Riešė, Riešės, Riešėje; Vilnius, Vilniaus; Naujoji, Naujosios.
 */
const SHORT_ENDINGS = setOf('a ai as e es i ia iai io is iu o os u us ys');
const LONG_ENDINGS = setOf('aus ias iaus ies ios ius uje iuje yje oje ioje eje uose iuose ose iose ese yse');
/** Of "the new", "the big" in names: Naujoji Akmenė, Didysis Raistas. */
const DEFINITE_ENDINGS = setOf(
  'oji ioji asis iasis ysis ieji osios iosios ojo iojo uju iuju ojoje iojoje ajame iajame uosiuose iuosiuose osiose iosiose',
);
/** Each with the length of its longest and shortest ending, how many letters stay before it, and a mark. */
const ENDINGS = [
  [DEFINITE_ENDINGS, 9, 3, 3, '+'],
  [LONG_ENDINGS, 5, 3, 3, ''],
  [SHORT_ENDINGS, 3, 1, 2, ''],
] as const;

/**
 * What a normalized word can be without its ending: "bajoru" and "bajorai" -> "bajor". Without a
 * long one and without a short one, as only the word tells which it is: "naujoje" is "nauj" +
 * "oje", "pagoje" is "pagoj" + "e". At least three and two letters stay. A "+" marks a definite
 * ending: Naujoji and Naujosios are one name, Mažoji and Mažiai are not.
 *
 * "Kietis" is "Kiečio" and "Auksūdys" is "Auksūdžio": a "č" or "dž" before the ending is the
 * "t" or "d" it stands for. Numbers have no endings: "16-osios", the "III" of "Būdos III".
 */
export function stems(word: string): string[] {
  if (/\d|^[ivx]+$/.test(word)) return [word];
  const found: string[] = [];
  for (const [endings, longest, shortest, left, mark] of ENDINGS) {
    let length: number = longest;
    while (length >= shortest && (word.length - length < left || !endings.has(word.slice(-length)))) length -= 1;
    if (length >= shortest) found.push(word.slice(0, -length).replace(/dz$/, 'd').replace(/c$/, 't') + mark);
  }
  return found.length ? found : [word];
}

/** A word to look for in normalized texts. */
export type SearchWord = {
  word: string;
  stems: string[];
  /** What every form of the word starts with: the shortest stem, without a "t" that can be a "č". */
  core: string;
};

export function searchWord(word: string): SearchWord {
  const found = stems(word);
  const [shortest] = found.map((stem) => stem.replace('+', '')).sort((a, b) => a.length - b.length);
  return { word, stems: found, core: shortest.replace(/t$/, '') };
}

/** Whether another normalized word is a form of this one: "bajorai" of "bajoru". */
export const isForm = (other: string, { word, stems: mine, core }: SearchWord): boolean =>
  other === word ||
  // One letter has no other forms: not to look for them in thousands of names that start with it.
  (word.length > 1 && other.startsWith(core) && stems(other).some((stem) => mine.includes(stem)));

/** The words to look for of a search: "Riešės k., Bajorų g." -> rieses, bajoru. */
export function searchWords(query: string): SearchWord[] {
  const words = wordsOf(query);
  const names = words.filter((word) => !isMarker(word));
  return (names.length ? names : words).map(searchWord);
}

/** Whether a normalized text has a form of a word, not only as the start of a longer one. */
export const hasForm = (text: string, word: SearchWord): boolean =>
  text.includes(word.core) && (text.match(WORD) ?? []).some((other) => isForm(other, word));

/** Whether a normalized text has what was typed, also as a part of a word, or another form of it. */
export const hasWord = (text: string, word: SearchWord): boolean =>
  text.includes(word.core) && (text.includes(word.word) || hasForm(text, word));

/**
 * The streets (or house numbers) a search finds, in the order given: "J.Basanavičiaus" and
 * "Basanavičiaus gatvė 5" find "J. Basanavičiaus g.". The kind of street and a house number
 * count only if something has them.
 */
export function searchLabels(labels: string[], query: string): string[] {
  const words = wordsOf(query);
  const texts = labels.map(normalizeForSearch);
  const find = (typed: string[]) => {
    const required = typed.map(searchWord);
    return labels.filter((_, i) => required.every((word) => hasWord(texts[i], word)));
  };
  const found = find(words);
  const names = words.filter((word) => !STREET_WORDS.has(word) && !HOUSE_NUMBER.test(word));
  return found.length || !names.length ? found : find(names);
}

/**
 * Lithuanian alphabetical order (Š after S, Ž last). One collator for every comparison: given a
 * locale, Hermes builds a new one for each localeCompare call, and on Android it and `normalize`
 * go through Java, so sorting thousands of places on every keystroke froze the search.
 */
export const lithuanian = new Intl.Collator('lt');
