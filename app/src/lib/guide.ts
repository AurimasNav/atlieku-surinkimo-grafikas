import { GUIDE_ITEMS } from './guide-items';
import { isCustomArea, type Place, placeLabel, type Resolved } from './resolve';
import { WASTE_KINDS, type WasteKind } from './schedule';
import { normalizeForSearch } from './words';

/**
 * The "Which bin?" sorting guide: where an item goes, for the user's place.
 *
 * The items and their texts live in guide-items.ts, in every app language, rather than in the
 * locale files: they are content, not interface strings. This file finds items and works out
 * the advice for a place: a container the place doesn't have is replaced by its fallback (no
 * food waste bin: home compost or mixed waste), and a few rules differ by waste company.
 */

export const GUIDE_LANGUAGES = ['en', 'lt', 'ru', 'pl'] as const;
export type GuideLanguage = (typeof GUIDE_LANGUAGES)[number];
export type Localized = Record<GuideLanguage, string>;

/** Places other than the containers at home. Their names are in the locale files (guide.dest). */
export const OFF_CURB = ['deposit', 'shop', 'site', 'greenSite', 'textile', 'pharmacy', 'compost', 'orangeBag'] as const;
export type OffCurb = (typeof OFF_CURB)[number];
/** A container at home (a waste kind) or somewhere else to take the item. */
export type Destination = WasteKind | OffCurb;

export const GUIDE_CATEGORIES = [
  'food',
  'paper',
  'packaging',
  'glass',
  'garden',
  'hazardous',
  'bulky',
  'textile',
  'other',
] as const;
export type GuideCategory = (typeof GUIDE_CATEGORIES)[number];

/**
 * Waste companies whose rules differ in places: the two in Vilniaus r., Kauno švara and
 * Ekonovus in Kauno r. (one region here, with the sites of the Kaunas regional centre) and the
 * Telšiai regional centre (TRATC). Other companies get the general rules.
 */
export const REGIONS = ['nemencine', 'nemezio', 'kauno', 'mazeikiai'] as const;
export type Region = (typeof REGIONS)[number];

/**
 * Companies in the data that follow the rules of a region above: TRATC publishes its schedules
 * per municipality, and its rules are the same in all four.
 */
const SAME_RULES = new Map<string, Region>([
  ['telsiai', 'mazeikiai'],
  ['plunge', 'mazeikiai'],
  ['rietavas', 'mazeikiai'],
  // Kaišiadorių r. (SĮ „Kaišiadorių paslaugos“) is in the Kaunas regional centre's area, with a
  // site in Kaišiadorys (kaunoratc.lt/dgasa), and its glass and packaging are Ekonovus' (the
  // company's schedules page lists them as Ekonovus' schedules), as in Kauno r. Its food waste bin
  // isn't Kauno švara's, so not Kauno r.'s tip about food waste bags (OTHER_BINS).
  ['kaisiadorys', 'kauno'],
]);

/**
 * Waste types a company collects in some of its places without publishing their dates, so the
 * data can't tell whether a place has that container. None now: SĮ „Kaišiadorių paslaugos“' food
 * waste dates were in a PDF the data didn't read, and since it does, a Kaišiadorių r. place has
 * a food waste row where the company collects it (Kaišiadorys, Žiežmariai, Rumšiškės, Gudiena,
 * Pravieniškės, Aviliai and Stasiūnai, https://www.kaisiadoriupaslaugos.lt/informacija-gyventojams-7/).
 * Zarasų r. the same: the municipality charges for food waste in Zarasų m., Dusetų m. and Užtiltės
 * k. (https://www.zarasai.lt/veiklos-sritys/aplinkos-apsauga/atlieku-tvarkymas/269) and handed
 * out its bins there and in Dusetų vs. only
 * (https://zarasai.lt/globalios-naujienos/33/informacinis-pranesimas-apie-maisto-atlieku-rusiavima-807),
 * and its food waste scans name those places, which have a food waste row. 2027's no longer
 * names Užtiltės k., probably because most of it joined Dusetos in 2026; its 15 remaining
 * addresses read "not collected" from 1 January, which isn't confirmed.
 */
const UNPUBLISHED_KINDS = new Map<string, WasteKind[]>();

/**
 * Waste types a company also collects on streets its routes don't name: the routes are those of
 * the houses with a bin of their own. So where its rows of a type name the place's streets, a
 * street none of them names may still have that container, and the guide says what to do either
 * way rather than "not collected". TRATC's food waste: the routes are of the bins it hands out to
 * the private houses that ask for one, and a house without one can still ask
 * (https://tratc.lt/telsiu-gyventojams-jau-pradeti-dalinti-nauji-konteineriai). It is putting up
 * food waste containers in yards, 66 sites planned in Mažeikių r. and 40 in Telšių r.
 * (https://tratc.lt/telsiu-regione-prasideda-naujas-atlieku-rusiavimo-kulturos-etapas), and gives
 * apartment buildings' residents caddies to carry food waste to the food waste container (Plungė
 * in 2026, Telšiai and Mažeikiai in 2027: its answer in
 * https://lrt.lt/naujienos/lietuvoje/2/3003100/problema-tik-vilniuje-kaip-su-maisto-atliekomis-tvarkosi-kiti-lietuvos-regionai).
 * Plungės r.'s page links a food waste schedule for apartment buildings ("DAUGIABUČIAI") that
 * names no street (https://tratc.lt/atlieku-surinkimo-grafikai/atlieku-surinkimo-grafikai-plunge/).
 * A place whose data has no food waste row isn't one of these: not collected there.
 */
const SHARED_KINDS = new Map<string, WasteKind[]>([
  ['mazeikiai', ['food']],
  ['telsiai', ['food']],
  ['plunge', ['food']],
]);

/**
 * Containers of a company that follows another company's rules (SAME_RULES) whose tips about
 * that container (`tipFor`) aren't its own: SĮ „Kaišiadorių paslaugos“ hands out compostable bags
 * for its food waste bins
 * (https://www.kaisiadoriupaslaugos.lt/maisto-atlieku-rusiavimo-priemoniu-dalijimas-gyventojams/),
 * and Kauno r.'s tip is about a paper or plastic bag.
 */
const OTHER_BINS = new Map<string, WasteKind[]>([['kaisiadorys', ['food']]]);

export type GuideRule = {
  /** Where it goes, best first; more than one reads "A, or B". */
  to: Destination[];
  /** Instead of a container the place doesn't have; by default see defaultFallback(). */
  fallback?: Destination[];
  tip?: Localized;
  /**
   * The tip is about this container (Kauno švara's bags for food waste): where the place doesn't
   * have it, or has another company's (otherBins), the item's general tip is shown instead.
   */
  tipFor?: WasteKind;
};

export type GuideItem = GuideRule & {
  id: string;
  category: GuideCategory;
  /** The name shown first, then other words people search for. */
  names: Record<GuideLanguage, string[]>;
  /** Fine for a home compost heap, so it's offered when there is no food or green waste bin. */
  compost?: boolean;
  /** Where a company's rule differs from the general one, with the source in a comment. */
  regions?: Partial<Record<Region, Partial<GuideRule>>>;
};

export type Advice = {
  /** Where to take it, best first. */
  to: Destination[];
  /** The item's usual container isn't collected at the user's place, so `to` is the fallback. */
  missing?: WasteKind;
  /** We don't know the user's containers: what to do without the usual one. */
  otherwise?: { kind: WasteKind; to: Destination[] };
  tip?: Localized;
};

export const isKind = (destination: Destination): destination is WasteKind =>
  (WASTE_KINDS as readonly string[]).includes(destination);

export function guideLanguage(language: string): GuideLanguage {
  const code = language.slice(0, 2) as GuideLanguage;
  return GUIDE_LANGUAGES.includes(code) ? code : 'en';
}

/** Like normalizeForSearch, plus the Polish "ł" (no combining mark to strip) and no punctuation. */
export function normalizeGuide(text: string): string {
  return normalizeForSearch(text)
    .replace(/ł/g, 'l')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
}

const normalized = new Map<string, string[]>();
function namesOf(item: GuideItem, language: GuideLanguage): string[] {
  const key = `${item.id}:${language}`;
  let names = normalized.get(key);
  if (!names) {
    names = item.names[language].map(normalizeGuide);
    normalized.set(key, names);
  }
  return names;
}

/** 0 when the item doesn't match; higher for exact and leading matches, and for its main name. */
function score(names: string[], phrase: string, words: string[]): number {
  let best = 0;
  names.forEach((name, index) => {
    let points = 0;
    if (name === phrase) points = 100;
    else if (name.startsWith(phrase)) points = 80;
    else if (words.every((word) => name.split(' ').some((part) => part.startsWith(word)))) points = 60;
    else if (words.every((word) => name.includes(word))) points = 40;
    if (points && index === 0) points += 5;
    best = Math.max(best, points);
  });
  return best;
}

export const displayName = (item: GuideItem, language: GuideLanguage) => item.names[language][0];

const byName = (language: GuideLanguage) => (a: GuideItem, b: GuideItem) =>
  displayName(a, language).localeCompare(displayName(b, language), language);

/**
 * Items whose names contain every word of the query, ignoring case and diacritics ("dezute"
 * finds "dėžutė"), best matches first. Searches the app's language, and every language if that
 * finds nothing. Without a query: the items of `category`, alphabetically, or none.
 */
export function searchGuide(query: string, language: GuideLanguage, category?: GuideCategory): GuideItem[] {
  const pool = category ? GUIDE_ITEMS.filter((item) => item.category === category) : GUIDE_ITEMS;
  const phrase = normalizeGuide(query);
  const words = phrase.split(' ').filter(Boolean);
  if (!words.length) return category ? [...pool].sort(byName(language)) : [];

  const search = (languages: readonly GuideLanguage[]) =>
    pool
      .map((item) => ({ item, points: Math.max(...languages.map((l) => score(namesOf(item, l), phrase, words))) }))
      .filter(({ points }) => points > 0)
      .sort((a, b) => b.points - a.points || byName(language)(a.item, b.item))
      .map(({ item }) => item);
  const results = search([language]);
  return results.length ? results : search(GUIDE_LANGUAGES);
}

/** Shown before anything is typed. */
export const POPULAR = [
  'pizza-box',
  'batteries',
  'yogurt-cup',
  'light-bulbs',
  'tetra-pak',
  'peels',
  'jars',
  'clothes',
  'medicines',
  'styrofoam',
];

export function guideItem(id: string): GuideItem | undefined {
  return GUIDE_ITEMS.find((item) => item.id === id);
}

/** The company whose rules apply to the place, if we know it. */
export function regionOf(place: Place | null, resolved: Resolved): Region | undefined {
  if (place?.kauno) return 'kauno';
  const official = resolved.areas.find((area) => !isCustomArea(area));
  if (!resolved.location && !official) return undefined;
  // Nemenčinės komunalininkas' places and rows have no provider (see schedule.ts).
  const provider = resolved.location?.provider ?? official?.provider ?? 'nemencine';
  if (SAME_RULES.has(provider)) return SAME_RULES.get(provider);
  return (REGIONS as readonly string[]).includes(provider) ? (provider as Region) : undefined;
}

/**
 * Containers the place has, or undefined if we can't tell (no place, or the data isn't loaded).
 * A kind counts unless it isn't collected there or the user said they don't have it. Every home
 * has a mixed waste container. In Kauno r. glass and packaging are emptied by UAB „Ekonovus“,
 * whose schedules don't cover every address, but every home has them.
 */
export function availableKinds(place: Place | null, resolved: Resolved): Set<WasteKind> | undefined {
  if (!place) return undefined;
  const known = WASTE_KINDS.filter((kind) => resolved.kinds[kind].status !== 'none');
  if (!known.length) return undefined;
  const kinds = new Set<WasteKind>(['household', ...known]);
  if (place.kauno) {
    for (const kind of ['packaging', 'glass'] as const) if (place.choices[kind] !== null) kinds.add(kind);
  }
  return kinds;
}

/**
 * Containers the place may or may not have: the user didn't say they have none, and its company
 * collects them in some places without publishing the dates (UNPUBLISHED_KINDS), or on streets its
 * rows don't name (SHARED_KINDS: a place whose rows of the kind name its streets, on a street none
 * of them names). A row the user picked that the data no longer has counts as not saying.
 */
export function unknownKinds(place: Place | null, resolved: Resolved): WasteKind[] {
  if (!place || place.kauno) return [];
  const provider = resolved.location?.provider ?? '';
  const shared = (SHARED_KINDS.get(provider) ?? []).filter((kind) => resolved.location?.schedule?.[kind]?.streets);
  const kinds = [...new Set([...(UNPUBLISHED_KINDS.get(provider) ?? []), ...shared])];
  return kinds.filter((kind) => place.choices[kind] !== null && resolved.kinds[kind].status === 'none');
}

/** Containers the place has from a company whose region's tips about them aren't its own (OTHER_BINS). */
export function otherBins(place: Place | null, resolved: Resolved): WasteKind[] {
  if (!place || place.kauno) return [];
  return OTHER_BINS.get(resolved.location?.provider ?? '') ?? [];
}

/**
 * The line above the guide's items: whose advice they are. `forPlace` names the place (its
 * location or Kauno r. address). A company without rules of a region here (regionOf) gets the
 * general rules, but the advice is still the place's: its containers decide where things go (food
 * waste "not collected" where the data has no food waste row). `forYourPlace` is a place without
 * a name (rows picked by hand, or only the user's own schedules) that has rows now, when the
 * advice uses its containers (`available`, from availableKinds: none before the data is on the
 * phone). `general` is everything else: no place, or one whose location or row is gone from the
 * schedules (home asks to choose it again).
 */
export type GuideCaption = { key: 'forPlace'; place: string } | { key: 'forYourPlace' } | { key: 'general' };

export function guideCaption(place: Place | null, resolved: Resolved, available: Set<WasteKind> | undefined): GuideCaption {
  const { name } = placeLabel(place, resolved);
  if (name) return { key: 'forPlace', place: name };
  // Without a location, a company's rules come from a row the place has, so it has rows.
  return available && resolved.areas.length ? { key: 'forYourPlace' } : { key: 'general' };
}

/** Where things go when the place has no container of `kind`. */
function defaultFallback(kind: WasteKind, item: GuideItem, region: Region | undefined): Destination[] {
  switch (kind) {
    case 'food': {
      // Vilniaus r. collects food waste in orange bags put in the mixed waste container
      // (https://vrsa.lt/titulinio-naujienos/424/vilniaus-rajono-gyventojams-nemokami-oranziniai-maiseliai-maisto-atliekoms-rusiuoti:6624).
      const vilnius = region === 'nemencine' || region === 'nemezio';
      return [...(item.compost ? (['compost'] as const) : []), vilnius ? 'orangeBag' : 'household'];
    }
    case 'green':
      return ['compost', 'greenSite'];
    default:
      // Bulky waste sites take packaging and glass too (vaatc.lt, kaunoratc.lt, tratc.lt).
      return ['site'];
  }
}

const unique = <T>(list: T[]) => [...new Set(list)];

/**
 * Where the item goes for this place. `available` comes from availableKinds(): a container the
 * place doesn't have is replaced by the fallback, and when we don't know (no place, or one of
 * `unknown`, from unknownKinds()), the fallback for the first container is given as `otherwise`.
 * `other`, from otherBins(): containers whose tips of the region aren't the place's.
 */
export function advise(
  item: GuideItem,
  region: Region | undefined,
  available: Set<WasteKind> | undefined,
  unknown: WasteKind[] = [],
  other: WasteKind[] = [],
): Advice {
  const rule: GuideRule = { to: item.to, fallback: item.fallback, tip: item.tip, ...(region && item.regions?.[region]) };
  const own = (kind: WasteKind) => available?.has(kind) && !other.includes(kind);
  const tip = rule.tipFor && available && !own(rule.tipFor) ? item.tip : rule.tip;
  const fallbackFor = (kind: WasteKind) => {
    const list = (rule.fallback ?? defaultFallback(kind, item, region)).filter(
      (destination) => !isKind(destination) || !available || available.has(destination),
    );
    return list.length ? list : (['site'] as Destination[]);
  };

  if (!available) {
    const kind = rule.to.find((destination): destination is WasteKind => isKind(destination) && destination !== 'household');
    return { to: rule.to, tip, otherwise: kind && { kind, to: fallbackFor(kind) } };
  }
  let missing: WasteKind | undefined;
  let otherwise: Advice['otherwise'];
  const to = rule.to.flatMap((destination) => {
    if (!isKind(destination) || available.has(destination)) return [destination];
    if (unknown.includes(destination)) {
      otherwise ??= { kind: destination, to: fallbackFor(destination) };
      return [destination];
    }
    missing ??= destination;
    return fallbackFor(destination);
  });
  return { to: unique(to), missing, ...(otherwise ? { otherwise } : {}), tip };
}

/** Lists of places for a destination in the region, where a regional waste centre publishes one. */
export function locationsUrl(destination: Destination, region: Region | undefined): string | undefined {
  if (destination === 'deposit') return 'https://grazintiverta.lt/';
  const vilnius = region === 'nemencine' || region === 'nemezio';
  if (destination === 'site') {
    if (vilnius) return 'https://www.vaatc.lt/atlieku-pridavimas/dideliu-gabaritu-atlieku-surinkimo-aiksteles/';
    if (region === 'kauno') return 'https://kaunoratc.lt/dgasa/';
  }
  if (destination === 'greenSite') {
    if (vilnius) return 'https://www.vaatc.lt/atlieku-pridavimas/zaliuju-atlieku-surinkimo-aiksteles/';
    if (region === 'kauno') return 'https://kaunoratc.lt/zaka/';
  }
  if ((destination === 'site' || destination === 'greenSite') && region === 'mazeikiai') {
    return 'https://tratc.lt/atlieku-priemimo-tvarka-ir-ikainiai/tratc-atlieku-surinkimo-aiksteles/';
  }
  return undefined;
}
