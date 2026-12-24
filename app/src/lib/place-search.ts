import { type KaunoTown, municipalityOf } from './kauno';
import { type Location, type Provider, providerMunicipality } from './schedule';
import {
  ELDERSHIP_WORDS,
  hasForm,
  hasWord,
  HOUSE_NUMBER,
  isForm,
  isMarker,
  lithuanian,
  MUNICIPALITY_WORDS,
  normalizeForSearch,
  POSTCODE,
  type SearchWord,
  searchWord,
  SETTLEMENT_TYPES,
  STREET_WORDS,
  WORD,
  wordsOf,
} from './words';

/** A settlement of schedule.json, or a town of the Kauno švara data whose address is asked next. */
export type FoundPlace = { location: Location; kauno?: undefined } | { kauno: KaunoTown; location?: undefined };

export type PlaceSearch = {
  places: FoundPlace[];
  /** The street typed with the place, as typed: "Sodų g." of "Riešė, Sodų g. 5". */
  street?: string;
};

// --- what is searched ----------------------------------------------------------

/** A place with its texts as normalizeForSearch writes them. */
type Entry = {
  place: FoundPlace;
  /** Its names, without the type, and the words of each. */
  names: string[];
  parts: string[][];
  type?: string;
  eldership: string;
  municipality: string;
  /** Where every typed word is looked for: the names, the eldership and the type. */
  text: string;
};

/** The places of a list in alphabetical order, and what tells the words of an address apart. */
type Index = {
  entries: Entry[];
  elderships: string[];
  municipalities: string[];
  /** Names with a word that otherwise says what the one before it is: the village "Ašmenos Kelias". */
  names: string[];
};

function indexOf<T extends object>(items: readonly T[], sortName: (item: T) => string, entry: (item: T) => Entry): Index {
  const entries = items
    .map((item) => ({ item, name: sortName(item) }))
    .sort((a, b) => lithuanian.compare(a.name, b.name))
    .map(({ item }) => entry(item));
  const all = (field: 'eldership' | 'municipality') => [...new Set(entries.map((e) => e[field]))].filter(Boolean);
  const names = entries.flatMap((e) => e.names).filter((name) => name.split(' ').slice(1).some(isMarker));
  return { entries, elderships: all('eldership'), municipalities: all('municipality'), names };
}

/** "silales r." -> "silales": what it is isn't a word of its name (the "R." of "Telšiai R. Kalantos g."). */
const withoutKind = (text: string) => text.replace(/ \S+\.$/, '');

/** The same few elderships, types and companies are on thousands of places. */
function remembered<K>(find: (key: K) => string): (key: K) => string {
  const seen = new Map<K, string>();
  return (key) => {
    let found = seen.get(key);
    if (found === undefined) seen.set(key, (found = find(key)));
    return found;
  };
}

// Each list is normalized and sorted once (by identity, so a new download gets a new one), and a
// search only filters it: sorting thousands of places on every keystroke froze the search.
const NONE: Location[] = [];
const locationIndexes = new WeakMap<readonly Location[], { providers?: Provider[]; index: Index }>();
function indexOfLocations(locations: readonly Location[], providers: Provider[] | undefined): Index {
  const known = locationIndexes.get(locations);
  if (known && known.providers === providers) return known.index;
  const normalize = remembered(normalizeForSearch);
  const municipalityName = remembered((name: string) => withoutKind(normalizeForSearch(name)));
  const ofProvider = remembered((id: string | undefined) => providerMunicipality(providers, id) ?? '');
  const index = indexOf(
    locations,
    (location) => location.name,
    (location) => {
      const name = normalizeForSearch(location.name);
      const type = normalize(location.type);
      const eldership = normalize(location.district);
      return {
        place: { location },
        names: [name],
        parts: [name.split(' ')],
        type: SETTLEMENT_TYPES.get(type.replace('.', '')),
        eldership,
        municipality: municipalityName(location.municipality ?? ofProvider(location.provider)),
        text: `${name} ${eldership} ${type}`,
      };
    },
  );
  locationIndexes.set(locations, { providers, index });
  return index;
}

const townIndexes = new WeakMap<readonly KaunoTown[], Index>();
function indexOfTowns(towns: readonly KaunoTown[]): Index {
  const known = townIndexes.get(towns);
  if (known) return known;
  const index = indexOf(
    towns,
    (town) => town.town,
    (town) => {
      // "Akademijos mstl.", and its name in the Address Register, "Akademija".
      const [, name, type] = /^(.*?)(?: (\S+))?$/.exec(normalizeForSearch(town.town)) ?? [];
      const known = SETTLEMENT_TYPES.get((type ?? '').replace('.', ''));
      const names = [known ? name : normalizeForSearch(town.town), ...(town.registerName ? [normalizeForSearch(town.registerName)] : [])];
      const eldership = normalizeForSearch(town.eldershipName);
      return {
        place: { kauno: town },
        names,
        parts: names.map((text) => text.split(' ')),
        type: known,
        eldership: withoutKind(eldership),
        municipality: withoutKind(normalizeForSearch(municipalityOf(town))),
        text: `${names.join(' ')} ${eldership} ${type ?? ''}`,
      };
    },
  );
  townIndexes.set(towns, index);
  return index;
}

// --- what was typed ------------------------------------------------------------

type Token = {
  word: string;
  start: number;
  end: number;
  /** Which part between commas it is in. */
  part: number;
  /**
   * What it is; undefined: a word of the place's name, or one nothing is known about. A marker
   * says what the word before it is ("k.", "sen."); an unknown is an eldership or a municipality
   * no place is in.
   */
  role?: 'eldership' | 'municipality' | 'street' | 'number' | 'marker' | 'unknown';
};

type Address = { tokens: Token[]; type?: string };

const isUnread = (token: Token | undefined): token is Token => token !== undefined && token.role === undefined;

function tokensOf(query: string): Token[] {
  const tokens: Token[] = [];
  let part = 0;
  let end = 0;
  for (const match of query.matchAll(WORD)) {
    if (/[,;\n]/.test(query.slice(end, match.index))) part += 1;
    end = match.index + match[0].length;
    tokens.push({ word: normalizeForSearch(match[0]), start: match.index, end, part });
  }
  return tokens;
}

/**
 * Tells the words of an address apart by what follows them: "Upynos k." is a settlement, "Upynos
 * sen." an eldership, "Šilalės r." a municipality and "Sodų g. 5" a street.
 */
function readAddress(query: string, lists: Index[]): Address {
  const tokens = tokensOf(query);
  const [elderships, municipalities, names] = (['elderships', 'municipalities', 'names'] as const).map((field) =>
    lists.flatMap((list) => list[field]),
  );
  let type: string | undefined;
  const others = (except: Token[]) =>
    tokens.some((token) => isUnread(token) && !isMarker(token.word) && !HOUSE_NUMBER.test(token.word) && !except.includes(token));
  // Where the words of a street can start: after a comma, or after another part of the address.
  let from = 0;
  const streets: { from: number; at: number; sure: boolean }[] = [];

  tokens.forEach((token, i) => {
    const { word, part } = token;
    if (part !== tokens[i - 1]?.part) from = i;
    if (HOUSE_NUMBER.test(word)) {
      token.role = 'number';
      // "Riešė, Sodų 5": the street of a house number, not of a postcode.
      if (i > from && isUnread(tokens[i - 1]) && !POSTCODE.test(word)) streets.push({ from, at: i, sure: false });
      return;
    }
    if (!isMarker(word)) return;
    // The word it is about, before it in the same part: "Kauno" of "Kauno r. sav.".
    let at = i - 1;
    while (tokens[at]?.part === part && tokens[at].role === 'marker') at -= 1;
    const subject = tokens[at]?.part === part ? tokens[at] : undefined;
    if (!subject) return;
    const [before, itself] = [searchWord(subject.word), searchWord(word)];
    if (names.some((name) => hasForm(name, before) && hasForm(name, itself))) return;
    // One letter can also be an initial in a street's name: "Telšiai, R. Kalantos g.".
    const next = tokens[i + 1]?.part === part ? tokens[i + 1].word : undefined;
    const initial = word.length === 1 && tokens.slice(i + 2).some((t) => t.part === part && STREET_WORDS.has(t.word) && t.word !== 'a');

    if (STREET_WORDS.has(word)) {
      // ... or the start of a word that is still being typed, until something follows it.
      if (initial || (word.length === 1 && token.end === query.length)) return;
      if (word === 'a' && (query[token.end] !== '.' || (next && !HOUSE_NUMBER.test(next)))) return;
      token.role = 'marker';
      streets.push({ from, at: i, sure: true });
      from = i + 1;
      return;
    }
    const known = MUNICIPALITY_WORDS.has(word) ? municipalities : ELDERSHIP_WORDS.has(word) ? elderships : undefined;
    if (known && isUnread(subject)) {
      const exact = known.some((name) => name.split(' ').includes(subject.word));
      if (!exact && initial) return;
      if (exact || known.some((name) => hasForm(name, before))) {
        const role = known === municipalities ? 'municipality' : 'eldership';
        subject.role = role;
        // Names of several words: "Kazlų Rūdos sav.", "Naujosios Akmenės kaimiškoji sen.".
        let name = subject.word;
        for (let j = at - 1; isUnread(tokens[j]) && tokens[j].part === part; j -= 1) {
          name = `${tokens[j].word} ${name}`;
          if (!known.some((other) => other.includes(name))) break;
          tokens[j].role = role;
        }
      } else if (others([subject])) subject.role = 'unknown';
    } else if (isUnread(subject)) type = SETTLEMENT_TYPES.get(word) ?? type;
    token.role = 'marker';
    from = i + 1;
  });

  for (const street of streets) {
    let words = tokens.slice(street.from, street.at).filter(isUnread);
    // "Telšiai Respublikos g.": with nothing else to be the place, the street is the last word,
    // until the search tells which words before it are the place's (typedStreet).
    if (words.length > 1 && !others(words)) words = words.slice(-1);
    // "Riešė 5": the place itself.
    if (street.sure || others(words)) for (const word of words) word.role = 'street';
  }
  return { tokens, type };
}

/**
 * The street as typed: the words said to be one ("Sodų g."), with those of `rest`, the words no
 * place explains, right before them ("Vytauto Didžiojo g."), or else the first of these.
 */
function typedStreet(query: string, tokens: Token[], rest: Token[]): string | undefined {
  const said = tokens.filter((token) => token.role === 'street');
  const mine = said.length ? said : rest;
  if (!mine.length) return undefined;
  let first = tokens.indexOf(mine[0]);
  let last = first;
  if (said.length) {
    while (rest.includes(tokens[first - 1])) first -= 1;
    last = tokens.indexOf(said.at(-1)!);
    if (tokens[last + 1]?.role === 'marker') last += 1; // its "g."
  } else while (rest.includes(tokens[last + 1])) last += 1;
  const { end } = tokens[last];
  return query.slice(tokens[first].start, query[end] === '.' ? end + 1 : end);
}

// --- the search ------------------------------------------------------------------

/**
 * The places an address, or a part of one, names: "Bajorų k.", "Upyna, Šilalės r.", "Riešė, Sodų
 * g. 5". A place is found if every word that isn't said to be something else is in its name, its
 * eldership or its type, as typed or in another form of the word; next to a word of the name, one
 * may also be the municipality ("Upyna Šilalė"). The eldership and the municipality typed narrow
 * that list, and are left out if nothing would be left.
 *
 * If no place has all the words, the first ones (or the last) that are the whole name of a place
 * are the place, and the others its street: "Riešė Sodų 5".
 *
 * First come the places of exactly the name typed, then of another form of it, then the names
 * that start with it; the type typed ("Babtų mstl.") first of those with the same name. Each in
 * Lithuanian alphabetical order, the Kauno r. towns last.
 */
export function searchPlaces(
  data: { locations?: Location[]; providers?: Provider[] } | null,
  towns: readonly KaunoTown[],
  query: string,
): PlaceSearch {
  if (!wordsOf(query).length) return { places: [] };
  const lists = [indexOfLocations(data?.locations ?? NONE, data?.providers), indexOfTowns(towns)];
  const { tokens, type } = readAddress(query, lists);
  const said = (role: Token['role']) => tokens.filter((token) => token.role === role);
  const eldership = said('eldership').map((token) => searchWord(token.word));
  const municipality = said('municipality').map((token) => searchWord(token.word));
  const street = said('street').length > 0;
  let names = said(undefined);
  if (!names.length && !eldership.length && !municipality.length) {
    // "Sodų g.": a street, but of which place? A word that is only the start of one: "k", "m".
    if (street) return { places: [] };
    names = tokens;
  }

  const typed = new Set(tokens.map((token) => token.word));
  const last = tokens.at(-1)!;
  const typing = last.end === query.length ? last.word : undefined;
  const narrowings = [
    { eldership, municipality },
    ...(eldership.length && municipality.length ? [{ eldership, municipality: [] }] : []),
    ...(eldership.length ? [{ eldership: [], municipality }] : []),
    ...(eldership.length || municipality.length ? [{ eldership: [], municipality: [] }] : []),
  ];

  const words = names.map((token) => searchWord(token.word));
  const candidates = lists.flatMap(({ entries }) =>
    words.length ? entries.filter(({ text }) => words.some((word) => text.includes(word.core))) : entries,
  );

  /** The places with all of `required`, the best first. `whole`: only those of exactly that name. */
  const find = (required: SearchWord[], whole: boolean): FoundPlace[] => {
    for (const narrow of narrowings) {
      // Without a name, the words of the eldership or the municipality order the places.
      const order = required.length ? required : [...narrow.eldership, ...narrow.municipality];
      if (!order.length) continue;
      const phrase = order.map(({ word }) => word).join(' ');
      const buckets: FoundPlace[][] = Array.from({ length: RANKS }, () => []);
      for (const entry of candidates) {
        if (!narrow.municipality.every((word) => hasForm(entry.municipality, word))) continue;
        if (!narrow.eldership.every((word) => hasWord(entry.eldership, word))) continue;
        if (!explains(entry, required, whole)) continue;
        const place = rank(entry, order, phrase, typed, typing, type);
        if (!whole || isWhole(place)) buckets[place].push(entry.place);
      }
      const found = buckets.flat();
      if (found.length) return found;
    }
    return [];
  };

  const loosely = () => ({ places: find(words, false), street: typedStreet(query, tokens, []) });
  if (!street) {
    const all = loosely();
    if (all.places.length) return all;
  }
  // With a street, the place is first one of exactly that name, not the others of its eldership.
  for (let count = words.length; count > 0; count -= 1) {
    for (const [start, end] of [[0, count], [words.length - count, words.length]]) {
      const places = find(words.slice(start, end), true);
      if (places.length) {
        const rest = names.filter((_, i) => i < start || i >= end);
        return { places, street: typedStreet(query, tokens, rest) };
      }
    }
  }
  return street ? loosely() : { places: [] };
}

/**
 * Whether a place has every word: as typed anywhere in its text, or in another form in its name,
 * each in a word of its own, and the rest in its eldership or municipality ("Šakiai Šakių" is
 * Šakiai of Šakių sen., not every Šakiai). `whole`: only words, not parts of them; the "A." of
 * "Riešė A. Smetonos" is not in "Avižienių".
 */
function explains({ parts, eldership, municipality, text }: Entry, words: SearchWord[], whole: boolean): boolean {
  const typedIn = (place: string, { word }: SearchWord) => !whole && place.includes(word);
  if (words.every((word) => typedIn(text, word))) return true;
  return parts.some((name) => {
    const free = [...name];
    const left = words.filter((word) => {
      const at = free.findIndex((part) => typedIn(part, word) || isForm(part, word));
      if (at >= 0) free.splice(at, 1);
      return at < 0;
    });
    return left.length < words.length && left.every((word) => typedIn(text, word) || hasForm(eldership, word) || hasForm(municipality, word));
  });
}

/**
 * How well a place's name fits what was typed, the best first. EXACT: the words typed are the
 * name. FORM: another form of it. STARTS: the name starts with what was typed. EXACT_MORE and
 * FORM_MORE: the name and more words (its eldership). FIRST: the name starts with the first word.
 * TYPING: a form of the word still being typed; "kala", on the way to "Kaladė", is one of Kalai
 * too. REST: found by its eldership, or by a later word. Next to the names that are whole, those
 * of places of another type than the one typed.
 */
const [EXACT, FORM, STARTS, EXACT_MORE, FORM_MORE, FIRST, TYPING, REST] = [0, 2, 4, 6, 8, 10, 12, 14];
const RANKS = REST + 1;
const isWhole = (found: number) => ![STARTS, FIRST, REST].includes(found);

function rank(
  { names, parts: ofNames, type }: Entry,
  words: SearchWord[],
  phrase: string,
  typed: Set<string>,
  typing: string | undefined,
  wanted: string | undefined,
): number {
  const starts = (text: string) => names.some((name) => name.startsWith(text));
  let best = starts(phrase) ? STARTS : starts(words[0].word) ? FIRST : REST;
  for (const parts of ofNames) {
    if (!words.some(({ core }) => parts[0].startsWith(core))) continue;
    const exact = parts.every((part) => typed.has(part));
    const forms = parts.map((part) => words.filter((word) => isForm(part, word)));
    if (!exact && !forms.every((found) => found.length)) continue;
    const used = new Set(forms.flat());
    const more = words.some((word) => !used.has(word));
    const unfinished = !exact && [...used].some((word) => word.word === typing);
    best = Math.min(best, exact ? (more ? EXACT_MORE : EXACT) : unfinished ? TYPING : more ? FORM_MORE : FORM);
  }
  return isWhole(best) && wanted && wanted !== type ? best + 1 : best;
}
