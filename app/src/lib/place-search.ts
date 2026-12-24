import { type KaunoTown, municipalityOf } from './kauno';
import { type Location, type Provider, providerMunicipality } from './schedule';
import {
  ELDERSHIP_WORDS,
  hasForm,
  hasWord,
  HOUSE_NUMBER,
  HOUSE_WORDS,
  isForm,
  isMarker,
  lithuanian,
  MUNICIPALITY_WORDS,
  normalizeForSearch,
  POSTCODE,
  searchLabels,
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
  /** The words between the commas without the street, normalized: "kauno m sav" of "Kalniečių g. 5, Kauno m. sav.". */
  parts: string[];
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
  /** "silales" of "silales r.": the "R." of "Telšiai R. Kalantos g." isn't a word of its name. */
  municipalityName: string;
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
  const municipalityName = remembered(withoutKind);
  const ofProvider = remembered((id: string | undefined) => providerMunicipality(providers, id) ?? '');
  const index = indexOf(
    locations,
    (location) => location.name,
    (location) => {
      const name = normalizeForSearch(location.name);
      const municipality = normalize(location.municipality ?? ofProvider(location.provider));
      const type = normalize(location.type);
      const eldership = normalize(location.district);
      return {
        place: { location },
        names: [name],
        parts: [name.split(' ')],
        type: SETTLEMENT_TYPES.get(type.replace('.', '')),
        eldership,
        municipality,
        municipalityName: municipalityName(municipality),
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
      const municipality = normalizeForSearch(municipalityOf(town));
      return {
        place: { kauno: town },
        names,
        parts: names.map((text) => text.split(' ')),
        type: known,
        eldership: withoutKind(eldership),
        municipality,
        municipalityName: withoutKind(municipality),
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

type Address = {
  tokens: Token[];
  type?: string;
  /** Whether several words were taken for the street, with others left for the place. */
  joined: boolean;
};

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
 * sen." an eldership, "Šilalės r." a municipality and "Sodų g. 5" a street. `split`: a street is
 * only the word before its "g.".
 */
function readAddress(query: string, lists: Index[], split: boolean): Address {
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
    const previous = tokens[i - 1]?.part === part ? tokens[i - 1] : undefined;
    const next = tokens[i + 1]?.part === part ? tokens[i + 1].word : undefined;
    if (previous?.role === 'number' && /^[a-z]$/.test(word)) {
      token.role = 'number'; // "5 B"
      return;
    }
    if (HOUSE_WORDS.has(word) && (previous?.role === 'number' || HOUSE_NUMBER.test(next ?? ''))) {
      token.role = 'marker';
      return;
    }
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
    // A letter that can be the start of the next word of a name: "Mažoji K", "Mažoji R".
    const unfinished = word.length === 1 && token.end === query.length;
    if (unfinished && SETTLEMENT_TYPES.has(word)) return;
    // One letter can also be an initial in a street's name: "Telšiai, R. Kalantos g.".
    const initial = word.length === 1 && tokens.slice(i + 2).some((t) => t.part === part && STREET_WORDS.has(t.word) && t.word !== 'a');

    if (STREET_WORDS.has(word)) {
      // ... or the start of a word that is still being typed, until something follows it ("Riešė
      // al"), and a street can be called after one: "Krantinės g.".
      if (initial || token.end === query.length || STREET_WORDS.has(next ?? '')) return;
      if (word === 'a' && (query[token.end] !== '.' || (next && !HOUSE_NUMBER.test(next)))) return;
      token.role = 'marker';
      streets.push({ from, at: i, sure: true });
      from = i + 1;
      return;
    }
    // "Kauno m. sav." is the city, not Kauno r. around it.
    const ofCity = tokens.slice(at + 1, i).some((between) => SETTLEMENT_TYPES.get(between.word) === 'm');
    const ofMunicipality = MUNICIPALITY_WORDS.has(word);
    const known = ofMunicipality ? municipalities.filter((name) => !ofCity || !name.endsWith(' r.')) : elderships;
    if ((ofMunicipality || ELDERSHIP_WORDS.has(word)) && isUnread(subject)) {
      const exact = known.some((name) => name.split(' ').includes(subject.word));
      if (!exact && initial) return;
      if (exact || known.some((name) => hasForm(name, before))) {
        const role = ofMunicipality ? 'municipality' : 'eldership';
        subject.role = role;
        // Names of several words: "Kazlų Rūdos sav.", "Naujosios Akmenės kaimiškoji sen.".
        let name = subject.word;
        for (let j = at - 1; isUnread(tokens[j]) && tokens[j].part === part; j -= 1) {
          name = `${tokens[j].word} ${name}`;
          if (!known.some((other) => other.includes(name))) break;
          tokens[j].role = role;
        }
      } else if (unfinished) return;
      else if (others([subject])) subject.role = 'unknown';
    } else if (isUnread(subject)) type = SETTLEMENT_TYPES.get(word) ?? type;
    token.role = 'marker';
    from = i + 1;
  });

  let joined = false;
  for (const street of streets) {
    let words = tokens.slice(street.from, street.at).filter(isUnread);
    if (words.length > 1) {
      // "Telšiai Respublikos g.": with nothing else to be the place, the street is the last word,
      // until the search tells which words before it are the place's (typedStreet).
      if (split || !others(words)) words = words.slice(-1);
      else joined = true;
    }
    // "Riešė 5": the place itself.
    if (street.sure || others(words)) for (const word of words) word.role = 'street';
  }
  return { tokens, type, joined };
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
 * For the order see `rank`. Each rank is in Lithuanian alphabetical order, the Kauno r. towns
 * last.
 */
export function searchPlaces(
  data: { locations?: Location[]; providers?: Provider[] } | null,
  towns: readonly KaunoTown[],
  query: string,
): PlaceSearch {
  if (!wordsOf(query).length) return { places: [], parts: [] };
  const lists = [indexOfLocations(data?.locations ?? NONE, data?.providers), indexOfTowns(towns)];
  const address = readAddress(query, lists, false);
  let found = searchAddress(query, lists, address);
  if (address.joined && !found.whole) {
    // "Riešė Sodų g. 5, Lietuva": the word left isn't the place, so it is before the street.
    const other = searchAddress(query, lists, readAddress(query, lists, true));
    if (other.whole || !found.places.length) found = other;
  }
  const { places, street, parts } = found;
  return { places, street, parts };
}

/** `whole`: whether the whole name of the first place was typed, and nothing is being typed after it. */
type Found = PlaceSearch & { whole: boolean };

function searchAddress(query: string, lists: Index[], { tokens, type }: Address): Found {
  const said = (role: Token['role']) => tokens.filter((token) => token.role === role);
  const eldership = said('eldership').map((token) => searchWord(token.word));
  const municipality = said('municipality').map((token) => searchWord(token.word));
  const saysStreet = said('street').length > 0;
  const parts = partsWithoutStreet(tokens);
  let names = said(undefined);
  if (!names.length && !eldership.length && !municipality.length) {
    // "Sodų g.": a street, but of which place? A word that is only the start of one: "k", "m".
    if (saysStreet) return { places: [], parts, whole: false };
    names = tokens;
  }

  const typed = new Set(tokens.map((token) => token.word));
  const last = tokens.at(-1)!;
  const typing = last.end === query.length ? last.word : undefined;
  // The words with their diacritics, as far as every form of them is the same.
  const starts = tokens
    .map(({ word, start, end }) => query.slice(start, end).normalize('NFC').toLowerCase().slice(0, searchWord(word).core.length))
    .filter(Boolean);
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

  /**
   * The places with the names from `start` to `end`, the best first. `whole`: only those of
   * exactly that name; the other words are then their street.
   */
  const find = (start: number, end: number, whole: boolean): Found => {
    const required = words.slice(start, end);
    const rest = whole ? names.filter((_, i) => i < start || i >= end) : [];
    const street = typedStreet(query, tokens, rest);
    for (const narrow of narrowings) {
      // Without a name, the words of the eldership or the municipality order the places.
      const order = required.length ? required : [...narrow.eldership, ...narrow.municipality];
      if (!order.length) continue;
      const phrase = order.map(({ word }) => word).join(' ');
      const ranks: FoundPlace[][] = Array.from({ length: RANKS }, () => []);
      for (const entry of candidates) {
        if (!narrow.municipality.every((word) => hasForm(entry.municipalityName, word))) continue;
        if (!narrow.eldership.every((word) => hasWord(entry.eldership, word))) continue;
        if (!explains(entry, required, whole)) continue;
        const place = rank(entry, order, phrase, typed, typing, type);
        if (!whole || isWhole(place)) ranks[place].push(entry.place);
      }
      const best = ranks.findIndex((places) => places.length > 0);
      if (best < 0) continue;
      const places = ranks.flatMap((same, i) => (isWhole(i) && same.length > 1 ? likelierFirst(same, starts, street) : same));
      return { places, street, parts, whole: isWhole(best) && best !== TYPING && best !== TYPING + OTHER_TYPE };
    }
    return { places: [], street, parts, whole: false };
  };

  const all = find(0, words.length, false);
  if (!saysStreet && all.places.length) {
    // "Riešė, g": a street is being typed after the comma, or an eldership. Riešė stays on top,
    // until the words say an eldership or a municipality it is in.
    const before = names.filter(({ part }) => part < last.part).length;
    if (!before || before === names.length || find(0, words.length, true).whole) return all;
    const place = find(0, before, true);
    return place.places.length ? { ...place, places: [...new Set([...place.places, ...all.places])] } : all;
  }
  // With a street, the place is first one of exactly that name, not the others of its eldership.
  for (let count = words.length; count > 0; count -= 1) {
    for (const start of new Set([0, words.length - count])) {
      const place = find(start, start + count, true);
      if (place.places.length) return place;
    }
  }
  return all;
}

/** What was typed between the commas, without the street, its "g." and the house number. */
function partsWithoutStreet(tokens: Token[]): string[] {
  const parts = new Map<number, string[]>();
  tokens.forEach((token, i) => {
    const ofStreet = token.role === 'marker' && (STREET_WORDS.has(token.word) || HOUSE_WORDS.has(token.word)) && i > 0;
    if (ofStreet || token.role === 'street' || token.role === 'number') return;
    parts.set(token.part, [...(parts.get(token.part) ?? []), token.word]);
  });
  return [...parts.values()].map((words) => words.join(' '));
}

/**
 * Places that fit what was typed equally well: first those with more words of it in the name
 * ("Būda I Trakų sen."), then those with its diacritics (Šakiškės and Sakiškės), then those that
 * have the street typed.
 */
function likelierFirst(places: FoundPlace[], starts: string[], street: string | undefined): FoundPlace[] {
  const score = ({ location, kauno }: FoundPlace) => {
    const names = location ? [location.name] : [withoutKind(kauno.town), kauno.registerName ?? ''];
    const same = names.some((name) => name && name.toLowerCase().split(' ').every((part) => starts.some((start) => part.startsWith(start))));
    const labels = (street && location?.streets?.map(([, label]) => label)) || [];
    return -4 * names[0].split(' ').length + (same ? 0 : 2) + (street && searchLabels(labels, street).length ? 0 : 1);
  };
  return places
    .map((place) => ({ place, score: score(place) }))
    .sort((a, b) => a.score - b.score)
    .map(({ place }) => place);
}

/**
 * Whether a place has every word: as typed anywhere in its text, or in another form in its name,
 * each in a word of its own, and the rest in its eldership or municipality ("Šakiai Šakių" is
 * Šakiai of Šakių sen., not every Šakiai). `whole`: only words, not parts of them; the "A." of
 * "Riešė A. Smetonos" is not in "Avižienių".
 */
function explains({ parts, eldership, municipalityName, text }: Entry, words: SearchWord[], whole: boolean): boolean {
  const typedIn = (place: string, { word }: SearchWord) => !whole && place.includes(word);
  if (words.every((word) => typedIn(text, word))) return true;
  return parts.some((name) => {
    const free = [...name];
    const left = words.filter((word) => {
      const at = free.findIndex((part) => typedIn(part, word) || isForm(part, word));
      if (at >= 0) free.splice(at, 1);
      return at < 0;
    });
    return left.length < words.length && left.every((word) => typedIn(text, word) || hasForm(eldership, word) || hasForm(municipalityName, word));
  });
}

/**
 * How well a place's name fits what was typed, the best first. EXACT: the words typed are the
 * name. FORM: another form of it. STARTS: the name starts with what was typed. EXACT_MORE and
 * FORM_MORE: the name and more words (its eldership). FIRST: the name starts with the first word.
 * TYPING: a form of the word still being typed; "kala", on the way to "Kaladė", is one of Kalai
 * too. REST: found by its eldership, or by a later word.
 *
 * A whole name of another type than the one typed is OTHER_TYPE lower: for "Šakių m." the town
 * Šakiai is before the village the Kauno r. data calls "Šakių k.".
 */
const [EXACT, FORM, STARTS, EXACT_MORE, FORM_MORE, FIRST, TYPING, REST] = [0, 1, 4, 5, 6, 9, 10, 13];
const OTHER_TYPE = 2;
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
  return isWhole(best) && wanted && wanted !== type ? best + OTHER_TYPE : best;
}
