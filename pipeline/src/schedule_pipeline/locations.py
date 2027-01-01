"""Links each settlement (and street) of the Address Register to its rows in every schedule.

The schedules describe their areas as free text in different shapes:

  household:  "Avižieniai (Akacijų aklg., Avižų g., ...)"            nominative, streets in ()
  packaging:  "Avižienių sen. kaimai : Bajorų k. tik Čiobrelių., Jurginų g. Bendorių k. ..."
  glass:      "Sužionių sen. kaimai iškyrus Pakryžės k., Veriškių k. Nemenčinės ..."

and Nemėžio komunalininkas lists many settlements per row, comma-separated, each with its
streets in brackets (see PlaceList):

  "Mickūnų" | "Akmenynė, Mažeikiai (be Kairėnų ir Girios g.), Mickūnų mstl. (Gaidūnų g., ...)"

Instead of parsing every street format, we find settlement mentions using the register's
official names (nominative and genitive), then look for that settlement's official street
names in the text that follows the mention. A row then covers either a whole settlement or
some of its streets. "<X> sen. kaimai" without a list, or with "išskyrus", covers the whole
seniūnija apart from the settlements listed after "išskyrus".

Only exact, unambiguous links are published as such. Anything else is published as a short
list of candidate rows, and the app asks the user to choose.

Each seniūnija is served by one company (model.Provider). A settlement is linked only to rows
of its own company, so a village of the same name elsewhere can't pick up another's row.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .model import Area, Kind, Provider, clean_text
from .registry import Registry, Settlement, Street, fold

KINDS: list[Kind] = ["household", "packaging", "glass"]

_UPPER = "A-ZĄČĘĖĮŠŲŪŽ"
_WORD = rf"[{_UPPER}][\wąčęėįšųūž-]*"
# Up to three capitalised words before a settlement type: "Aukštųjų Rusokų k.", "Visalaukės I k."
_MENTION = re.compile(rf"((?:{_WORD}\s+){{0,2}}{_WORD}(?:\s+I{{1,3}})?)\s*(k|vs|mstl|m)\s*\.", re.U)
# The initial of a settlement's first word, before a mention: "D. Riešės mstl.", "D.Gulbinų k.".
_INITIAL = re.compile(rf"(?<!\w)([{_UPPER}])\.\s*$")
_DISTRICT = re.compile(rf"({_WORD})\s+(?:sen|seniūnijos)\b\.?", re.U)
_EXCEPT = re.compile(r"i[sš]+kyrus", re.I)


@dataclass
class Clause:
    """One row's statement about one settlement."""

    area_id: str
    # Street keys this row covers; None = the whole settlement; empty = some streets, unrecognised.
    streets: set[str] | None
    fallback: bool = False  # from "<X> sen. kaimai": less specific than a named settlement
    # Only some houses of these streets ("Durpių g. 7, 10", a shared container site): one more
    # choice for the street, next to the row that serves the rest of it.
    extra: bool = False
    # Streets left out of a row of the whole settlement ("Dituvos k. išskyrus Žiemos g."): they
    # get the rows that name them, or none.
    excluded: frozenset[str] = frozenset()
    # Streets named only where the row's part of another street starts or ends ("Laisvės g.
    # (nuo Telšių g. iki Rietavo g.)"): the row serves them only if no row names them as streets
    # of their own, nor has the whole settlement.
    bound: bool = False
    # A part of the settlement named in words ("nuo Klaipėdos pusės iki Pervalkos g."): a street
    # it leaves out is in the settlement's other parts, unless a row names it.
    part: bool = False
    # The row has the settlement but these streets ("Mažosios Riešės vs. (išskyrus Kalno g.)"),
    # maybe only some of their houses ("Saldenės k. (išskyrus ... Pievų g. 50-50I)"), so they keep
    # it as a choice: the row is the other streets' if no row has all of the settlement.
    rest: bool = False
    # The house numbers of an `extra` clause's streets, (street key, number as house_numbers
    # writes it), where the reader keeps them (SectionRoutes.numbering): tratc.gained_places
    # compares them; a street without any is some houses of it, which ones not kept.
    numbers: frozenset[tuple[str, str]] = frozenset()


# House numbers as house_numbers reads them: a number, its letter, and the end of a range after a
# hyphen or "iki" ("16 iki 66A", "17 nr. iki 47 nr."), then which side of the street ("visi
# lyginiai"); or one end only ("nuo Nr. 36", "iki 12").
_NUMBERS = re.compile(
    r"(?:(?P<since>\bnuo\b)|(?P<until>\biki\b))?\s*(?:nr\b\.?)?\s*"
    r"(?P<first>\d+)\s*(?P<letter>[a-z](?![a-z]))?"
    r"(?:\s*(?:nr\b\.?)?\s*(?P<to>-|–|\biki\b)\s*(?:nr\b\.?)?\s*"
    r"(?P<last>\d+)\s*(?P<last_letter>[a-z](?![a-z]))?)?"
    r"(?:\s*(?:nr\b\.?)?\s*(?:(?:visi|tik)\s+)?(?P<side>(?:ne)?lygin\w*))?"
)
_SIDE = re.compile(r"\b(?P<side>(?:ne)?lygin\w*)")
# A text that names a street or a road besides its own: a stretch between them ("nuo Ajerų g.
# iki A5", "nuo Salos g. iki Vytauto g. lyginė pusė"), whose houses house_numbers can't tell.
_NAMES_A_STREET = re.compile(
    r"[^\W\d_]{2}\s+(?:g|al|pl|pr|skg|aklg|tak|takas|kel|a)\b\.?|sankryz|\b[^\W\d_]+\d"
)
# The words a text of one side of a street may have besides it: "(tik lyginiai)", "g. (lyginė
# pusė)".
_SIDE_ONLY = re.compile(r"\b(?:g|al|pl|skg|aklg|tak|takas|a|tik|visi|nr|(?:ne)?lygin\w*|pus\w*)\b")


def house_numbers(text: str) -> frozenset[str]:
    """The houses a text of some houses of a street names, written one way whatever the file's
    way: "Nr. 64" and "(tik 64)" are "64"; "11 A" is "11a"; "nuo 16 iki 66A lyginiai" and "16
    iki 66A lyginiai" are "16..66a even"; "nuo Nr. 36" is "36.."; "3-7" stays "3-7" (a range, or
    house 3 and its flat 7: the files write both so); "lyginiai" alone is "even". Neither the
    order nor the words ("tik", "nr.", "ir") count. Empty: no numbers, or a text that names
    another street or a road ("nuo Salos g. iki Vytauto g. sankryžos", "nuo Ajerų g. iki A5":
    which houses isn't known).
    """
    plain = unicodedata.normalize("NFD", text.casefold())
    plain = "".join(c for c in plain if unicodedata.category(c) != "Mn")
    if _NAMES_A_STREET.search(plain):
        return frozenset()
    found: set[str] = set()
    for m in _NUMBERS.finditer(plain):
        first = m["first"] + (m["letter"] or "")
        number = first
        if m["to"]:
            last = m["last"] + (m["last_letter"] or "")
            number = f"{first}-{last}" if m["to"] in "-–" else f"{first}..{last}"
        elif m["since"]:
            number = f"{first}.."
        elif m["until"]:
            number = f"..{first}"
        if m["side"]:
            number += " odd" if m["side"].startswith("ne") else " even"
        found.add(number)
    if not found and not re.search(r"[^\W\d_]", _SIDE_ONLY.sub("", plain)):
        found = {"odd" if m["side"].startswith("ne") else "even" for m in _SIDE.finditer(plain)}
    return frozenset(found)


@dataclass
class Index:
    registry: Registry
    by_name: dict[str, list[Settlement]] = field(default_factory=lambda: defaultdict(list))

    def __post_init__(self) -> None:
        for s in self.registry.settlements:
            for form in {fold(s.name), fold(s.genitive)}:
                self.by_name[form].append(s)
        self.districts = sorted({s.district for s in self.registry.settlements})

    def district(self, text: str) -> str | None:
        """Maps the schedules' spellings ("Sužionys", "Nemenčinės mst.") to register names."""
        words = fold(text).split()
        if not words:
            return None
        town = any(w in ("m", "mst", "miesto") for w in words[1:])
        best, best_len = None, 0
        for district in self.districts:
            first = fold(district).split()[0]
            common = len(_common_prefix(words[0], first))
            is_town = "miesto" in fold(district)
            if common >= 5 and is_town == town and common > best_len:
                best, best_len = district, common
        return best

    def candidates(self, name: str, district: str | None, strict: bool = False) -> list[Settlement]:
        """Settlements called `name`, preferring those in `district`; with `strict`, only those."""
        key = fold(name)
        hits = self.by_name.get(key, [])
        if district:
            in_district = [s for s in hits if s.district == district]
            if not in_district:
                # "Akmena" in a schedule covers the register's "Akmena I" and "Akmena II".
                in_district = [
                    s
                    for s in self.registry.settlements
                    if s.district == district
                    and any(
                        re.fullmatch(re.escape(key) + r" i{1,3}", fold(form))
                        for form in (s.name, s.genitive)
                    )
                ]
            if not in_district:
                # The schedules sometimes spell names differently from the register
                # ("Kalikstiškiai" for "Kalikstiškės", "Visalaukė" for "Visalaukė I"). Accept a
                # near match, but only inside the same seniūnija.
                in_district = [
                    s
                    for s in self.registry.settlements
                    if s.district == district
                    and any(_near(key, fold(form)) for form in (s.name, s.genitive))
                ]
            hits = in_district if strict else (in_district or hits)
        return list({s.code: s for s in hits}.values())

    def initialled(self, initial: str, name: str, district: str | None) -> list[Settlement]:
        """The settlements called `name` after a first word written as its initial, preferring
        those in `district`: "D.", "Riešės" is Didžioji Riešė, "M.", "Riešės" Mažoji Riešė."""
        letter, key = fold(initial), fold(name)
        hits = [
            s
            for s in self.registry.settlements
            if any(
                first.startswith(letter) and rest == key
                for first, _, rest in (fold(form).partition(" ") for form in (s.name, s.genitive))
            )
        ]
        return [s for s in hits if s.district == district] or hits

    def find(self, name: str, district: str | None) -> Settlement | None:
        hits = self.candidates(name, district)
        return hits[0] if len(hits) == 1 else None


def _near(a: str, b: str) -> bool:
    """Same word apart from a grammatical ending: "kalikstiskiai" ~ "kalikstiskes",
    but not "akmena" ~ "akmenele" (an extra syllable is a different name)."""
    common = len(_common_prefix(a, b))
    if common < 5:
        return False
    endings = (a[common:], b[common:])
    return all(len(e) <= 3 and set(e) <= set("aeiouys") for e in endings)


def _one_off(a: str, b: str) -> bool:
    """A typo: one letter changed, missing or added, in a word long enough not to be another
    name ("Padvarnikai" for "Padvarninkai", "Zastaičių" for "Zastaučių")."""
    if a == b or min(len(a), len(b)) < 7 or abs(len(a) - len(b)) > 1:
        return False
    n = len(_common_prefix(a, b))
    return a[n + 1 :] == b[n + 1 :] or a[n:] == b[n + 1 :] or a[n + 1 :] == b[n:]


def _typo(a: str, b: str) -> bool:
    """One letter off, or two neighbouring letters swapped ("Klipčšių" for "Klipščių")."""
    if a == b or _one_off(a, b):
        return a != b
    n = len(_common_prefix(a, b))
    return len(a) == len(b) >= 7 and a[n : n + 2] == b[n : n + 2][::-1] and a[n + 2 :] == b[n + 2 :]


def _other_vowels(a: str, b: str) -> bool:
    """The same word with other vowels in the same places ("Laukuvus" for "Laukavos"). Two real
    names can be that close too ("Lietaus" and "Liūties"): for a name that nothing else is."""
    return len(a) == len(b) >= 7 and all(
        x == y or {x, y} <= set("aeiouy") for x, y in zip(a, b, strict=True)
    )


def _common_prefix(a: str, b: str) -> str:
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return a[:n]


def street_key(street: Street) -> str:
    return f"s{street.code}"


def variant_key(label: str) -> str:
    return "v" + hashlib.sha1(fold(label).encode()).hexdigest()[:8]


def streets_in(text: str, settlement: Settlement, loose: bool = False) -> set[str]:
    """Official street names of `settlement` that appear in `text`, also when the schedule
    shortens a first name to its initial: "J.Bulhako g." is "Jano Bulhako g.".

    `loose` (Nemėžio's lists) also accepts several initials ("A. L. Bekiu" is "Augusto
    Liudviko Bekiu"), the surname alone when no other street ends with it ("Morkūno g."), and
    numbered streets in one go ("Tulpės 1,2,3,4-oji"). With its type, the surname alone is also
    the one street of that type that ends with it ("Jucio skg." is A. Jucio skg. next to A.
    Jucio g.), unless a street is called by the surname alone or the text writes another
    initial before it ("P. Jucio skg.")."""
    folded = f" {fold(text)} "
    items: list[str] = []
    last_words: dict[str, int] = defaultdict(int)
    of_type: dict[tuple[str, str], int] = defaultdict(int)  # (last word, type) -> streets
    for street in settlement.streets:
        last = fold(street.name).split()[-1]
        last_words[last] += 1
        of_type[last, _street_type(street)] += 1
    names = {fold(t.name) for t in settlement.streets}

    def mentioned(street: Street) -> bool:
        words = fold(street.name).split()
        forms = [words]
        typed: list[str] = []  # the surname with its type, not after an initial
        if len(words) > 1:
            forms += [[w[0] for w in words[:k]] + words[k:] for k in range(1, len(words))]
            if not loose:
                forms = forms[:2]
            elif all(w.isalpha() for w in words) and len(words[-1]) >= 5:
                kind = _street_type(street)
                if last_words[words[-1]] == 1:
                    forms.append(words[-1:])
                elif of_type[words[-1], kind] == 1 and words[-1] not in names:
                    typed = [
                        f"{words[-1]} {spelling}"
                        for spelling, same in _STREET_TYPES.items()
                        if same == kind
                    ]
        if any(f" {' '.join(form)} " in folded for form in forms):
            return True
        if typed and not items:
            # Each item of a list folded on its own, so that a street's type before a comma
            # ("Laisvės g., Jucio skg.") can't pass for an initial.
            parts = re.split(r"[,;()]|\s[-–]\s", text)
            items.append(f" {' | '.join(fold(part) for part in parts)} ")
        return any(re.search(rf"(?<! [a-z]) {form} ", items[0]) for form in typed)

    found = {street_key(t) for t in settlement.streets if mentioned(t)}
    if loose:
        for stem, numbers in re.findall(r" ([a-z]+) ((?:\d+ )+)i?oji ", folded):
            wanted = set(numbers.split())
            for t in settlement.streets:
                m = re.fullmatch(rf"{stem} (\d+) i?o\w*", fold(t.name))
                if m and m.group(1) in wanted:
                    found.add(street_key(t))
    return found


def not_inside_longer(text: str, streets: set[str], settlement: Settlement) -> set[str]:
    """`streets` (of `settlement`, found in `text`) without those `text` names only inside the
    name of a longer one it names: "Lipskio Kalno g." is not also Kalno g., "Europos parko al."
    not also Parko al. (TRATC's routes)."""
    found = [t for t in settlement.streets if street_key(t) in streets]
    result = set(streets)
    for short in found:
        name = fold(short.name)
        longer = [
            other for t in found if (other := fold(t.name)) != name and f" {name} " in f" {other} "
        ]
        if not longer:
            continue
        rest = f" {fold(text)} "
        for other in longer:
            rest = rest.replace(f" {other} ", " ")
        if street_key(short) not in streets_in(rest, settlement, loose=True):
            result.discard(street_key(short))
    return result


def namesakes(
    hits: list[Settlement], district: str | None, text: str, named: set[str | None]
) -> list[Settlement]:
    """`hits` (Index.candidates) without the places that only share the name of one the row means.

    A row can put a village in an eldership the register doesn't ("Sudervės sen. kaimai: ...
    Švedų k.", of Avižienių sen.), but a name the row's eldership (`district`) doesn't have can
    also be a place the register doesn't know: Bezdonių sen.'s Ąžuolynė is not Ąžuolynė of
    Maišiagalos sen. So a settlement of another eldership is taken only if the row names that
    eldership too (`named`), or streets of the settlement (`text`, what the row says about it).
    Without an eldership, of several settlements of one name those whose streets the row names."""
    if district is None:
        by_street = [s for s in hits if streets_in(text, s)]
        return by_street or hits
    return [s for s in hits if s.district in {district, *named} or streets_in(text, s)]


def household_clauses(
    index: Index, area: Area, variants: dict[int, dict[str, str]]
) -> list[tuple[Settlement, Clause]]:
    """ "Avižieniai (Akacijų aklg., ...)" -> Avižieniai, streets {Akacijų, ...}."""
    district = index.district(area.district or "")
    name = re.sub(r"\s*\((k|vs|mstl|m)\.?\)", "", area.name)  # "Akmena (k.)"
    words = name.split()
    # Longest leading run of words that is a settlement name: "Mažoji Riešė (...)".
    for n in range(min(4, len(words)), 0, -1):
        head = re.sub(r"\(.*", "", " ".join(words[:n])).strip(" ,")
        hits = index.candidates(re.sub(r"\s+(k|vs|mstl|m)\.?$", "", head), district)
        if hits:
            break
    else:
        return []
    # `head` stops before any "(", so this keeps the whole street list.
    rest = name[name.index(head) + len(head) :].strip(" ,")
    hits = namesakes(hits, district, rest, set())
    if not hits:
        return []
    if not rest:
        # Applies to every match: "Akmena" -> "Akmena I" and "Akmena II".
        return [(s, Clause(area.id, None)) for s in hits]
    with_streets = [(s, streets_in(rest, s)) for s in hits]
    if any(streets for _, streets in with_streets):
        # One row can list streets of two same-named settlements (Bezdonys k. and mstl.).
        return [(s, Clause(area.id, streets)) for s, streets in with_streets if streets]
    if len(hits) > 1:
        return []
    # Not a street list, e.g. a garden community "S/B Telefonistas": offer it as its own choice.
    label = re.sub(r"^\(|\)$", "", rest).strip()
    key = variant_key(label)
    variants[hits[0].code][key] = label
    return [(hits[0], Clause(area.id, {key}))]


def listed_places(
    registry: Registry, area: Area, variants: dict[int, dict[str, str]]
) -> list[tuple[Settlement, Clause]]:
    """The places of a row that knows them (address_list.py)."""
    settlements = {s.code: s for s in registry.settlements}
    found = []
    for place in area.listed or []:
        settlement = settlements[place.settlement]
        variants[settlement.code].update(place.labels)
        if place.streets:
            found.append((settlement, Clause(area.id, set(place.streets))))
        if place.whole:
            found.append((settlement, Clause(area.id, None)))
    return found


def newest_list(clauses: list[Clause], areas: dict[str, Area]) -> list[Clause]:
    """What applies to a settlement that a list of addresses has (address_list.py): the list's
    rows. Next to them only what a list of private houses leaves out: apartment buildings, and a
    garden community the older rows name, which has no street of the register."""

    def beside(clause: Clause) -> bool:
        garden = clause.streets and all(key.startswith("v") for key in clause.streets)
        return areas[clause.area_id].group == "Daugiabučiai namai" or bool(garden)

    listed = any(areas[c.area_id].from_addresses for c in clauses)
    return [c for c in clauses if not listed or areas[c.area_id].from_addresses or beside(c)]


def listed_clauses(
    index: Index, area: Area
) -> tuple[list[tuple[Settlement, Clause]], list, list[str]]:
    """Packaging/glass rows. Returns explicit clauses, whole-seniūnija rules, and the places left
    out because only one of another eldership has the name (namesakes)."""
    clauses: list[tuple[Settlement, Clause]] = []
    left_out: list[str] = []
    whole_districts: list[tuple[str, set[int]]] = []  # (district, excluded settlement codes)

    # Split the row at "<X> sen." markers; text before the first marker has no district.
    markers = list(_DISTRICT.finditer(area.name))
    parts = [(None, area.name[: markers[0].start()] if markers else area.name)]
    for i, m in enumerate(markers):
        end = markers[i + 1].start() if i + 1 < len(markers) else len(area.name)
        parts.append((index.district(m.group(1)), area.name[m.end() : end]))
    named = {district for district, _ in parts}

    for district, text in parts:
        mentions: list[tuple[re.Match, list[Settlement]]] = []
        for m in _MENTION.finditer(text):
            words = m.group(1).split()
            initial = _INITIAL.search(text[: m.start()])
            if initial and (hits := index.initialled(initial[1], m.group(1), district)):
                mentions.append((m, hits))
                continue
            # Prefer the longest name: "Aukštųjų Rusokų" before "Rusokų".
            for k in range(len(words)):
                hits = index.candidates(" ".join(words[k:]), district)
                if hits:
                    mentions.append((m, hits))
                    break

        except_at = _EXCEPT.search(text)
        lead = text[: mentions[0][0].start()] if mentions else text
        if district and (
            (except_at and (not mentions or except_at.start() < mentions[0][0].start()))
            or (not mentions and re.fullmatch(r"\W*kaimai\W*", lead, re.I))
        ):
            excluded = {s.code for _, hits in mentions for s in hits}
            whole_districts.append((district, excluded))
            continue

        for i, (m, hits) in enumerate(mentions):
            end = mentions[i + 1][0].start() if i + 1 < len(mentions) else len(text)
            tail = text[m.end() : end]
            meant = namesakes(hits, district, tail, named)
            if not meant:
                left_out.append(f"{m.group(0)} ({district} sen.)")
            # "X k. tik <streets we don't recognise>" still covers only part of X: an empty set,
            # so it can't pass for the row of the whole settlement.
            restricted = bool(re.search(r"\btik\b", tail, re.I))
            rest = bool(_EXCEPT.match(tail.lstrip(" ,(")))
            for settlement in meant:
                streets = streets_in(tail, settlement)
                covered = streets or (set() if restricted else None)
                clauses.append((settlement, Clause(area.id, covered, rest=rest and bool(streets))))
    return clauses, whole_districts, left_out


# --- Nemėžio komunalininkas: lists of settlements ------------------------------

_QUOTES = "\"'“”„«»"
_TYPE_WORDS = {"k": "k.", "vs": "vs.", "mstl": "mstl.", "m": "m."}
# A settlement name, then optionally its type ("Mickūnų mstl.", "Kyviškių geležinkelio st.";
# "g." is a typo seen for "k.") and house numbers ("Voverių k. 1"). The dot is optional: a
# part's last dot is cut off with the comma after it.
_HEAD = re.compile(
    r"(?P<name>.+?)"
    r"(?:\s+(?:(?P<type>k|vs|mstl|m|g)\b\.?|(?P<station>gele[žz]inkelio\s+st)\b\.?))?"
    r"(?:\s+(?P<houses>\d+[A-Za-z]?(?:\s*,\s*\d+[A-Za-z]?)*))?",
    re.I,
)
# A garden community: 'SB „Rasa“', 'S/B "Legotė"', 'SB Prekyba'; Mažeikių r. 2027 writes
# 'Sb „Šaltinėlis“' too. Not a word that starts with "Sb" ("Sbarro"): no IGNORECASE.
_GARDEN = re.compile(
    rf"\bS(?:\s*/?\s*B|b\b)\s*[{_QUOTES}]?\s*([^{_QUOTES}(),]+?)\s*[{_QUOTES}]", re.U
)
# "(bendri)", "(bendro naud.)": shared containers; "(visi)": all; "(ind.)": private houses.
_NOTES = {"bendri": "shared", "bendro naud": "shared", "bendro naudojimo": "shared"}
_NOTES |= {"visi": "all", "ind": "all"}
# Rows or parts of rows that aren't homes: businesses, a cemetery, shops (by their brand, with a
# capital: "iki" is also "until", as in "Pergalės g. iki geležinkelio").
_NOT_HOMES = re.compile(
    r"\b(?:(?i:įmon\w*|kapinės|paukštynas|lentpjūvė|homanit)|Maxima|Iki|MAXIMA|IKI)\b"
)
_HOUSE_NUMBERS = re.compile(r"\b(g|pl|al|skg|aklg|tak|kel)\s*\.\s*\d", re.I)
_RANGE = re.compile(r"\b(nuo|iki)\b[^,()]*", re.I)  # "Pergalės g. nuo 35 iki galo"
_PARTLY = re.compile(r"[^,()]*\b(nuo|iki)\b[^,()]*", re.I)  # the street with its range
_EXCLUDING = re.compile(r"^\s*(be|i[sš]kyrus)\b", re.I)
_ROMAN = re.compile(r"I{1,3}|IV|V")


def split_places(text: str) -> list[str]:
    """Splits a row at the commas between settlements, not those inside brackets. A bracket
    followed by a capital also ends a part (a missing comma: "Migūnai (...) Raguvėlė")."""
    parts: list[str] = []
    depth, start, i = 0, 0, 0
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
            gap = re.match(rf"\s+(?=[{_UPPER}])", text[i + 1 :])
            if depth == 0 and gap:
                parts.append(text[start : i + 1])
                i = start = i + 1 + gap.end()
                continue
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return [p.strip(" .;") for p in parts if p.strip(" .;")]


def garden_label(text: str) -> tuple[str, str] | None:
    """'SB „Rasa“', 'SB"Atžalynas-2"', 'SB Prekyba' -> (variant key, 'SB „Rasa“')."""
    match = _GARDEN.search(text + '"')
    if not match:
        return None
    name = re.sub(r"\s*-\s*", "-", match.group(1).strip())
    label = f"SB „{name}“"
    return variant_key(label), label


@dataclass
class _Place:
    settlement: Settlement
    streets: set[str] | None
    extra: bool
    fallback: bool


class PlaceList:
    """Reads one row of a provider whose rows list many settlements:

        Akmenynė, Mažeikiai (be Kairėnų ir Girios g.), Mickūnų geležinkelio st.,
        Uosininkai I, II, Mickūnų mstl. (Gaidūnų g., ...), SB „Rasa“- Piktakonių k.

    Names are nominative, or genitive with their type; brackets hold streets ("be ..." and
    "išskyrus ..." list the streets that are not included), garden communities (SB, offered as
    one more choice in the street list) or a note ("bendri": shared containers, one more choice
    next to the row of the houses). House numbers mean only some houses of those streets.
    """

    def __init__(
        self,
        index: Index,
        provider: Provider,
        variants: dict[int, dict[str, str]],
        gardens: dict[str, dict[str, int]] | None,
    ) -> None:
        self.index = index
        self.provider = provider
        self.variants = variants
        # district -> garden key -> settlement code, from rows that say where a garden is;
        # None while collecting them (first pass).
        self.gardens = gardens
        # Parts of the last row read that name no settlement we know.
        self.unknown: list[str] = []

    def settlements(self, name: str, district: str | None, kind: str | None) -> list:
        hits = [
            s
            for s in self.index.candidates(name, district, strict=True)
            if s.district in self.provider.elderships
        ]
        if kind:
            hits = [s for s in hits if s.abbr == kind] or hits
        else:
            # "Kena" is the village, not the railway station of the same name.
            hits = [s for s in hits if s.abbr != "glž. st."] or hits
        return hits

    def clauses(self, area: Area) -> tuple[list[tuple[Settlement, Clause]], bool]:
        """Returns the clauses and whether the row only names places that aren't homes."""
        self.unknown = []
        district = self.index.district(area.district or "")
        if district not in self.provider.elderships:
            return [], False
        shared_row = (area.group or "") == "Daugiabučiai namai"
        places: list[_Place] = []
        homes = False
        previous: _Place | None = None
        base = ""  # "Uosininkai" in "Uosininkai I, II, III"
        for part in split_places(area.name):
            head, _, rest = part.partition("(")
            spec = rest.rsplit(")", 1)[0] if rest else None
            head = head.strip(" .,-")
            if _NOT_HOMES.search(head) or (spec is not None and _NOT_HOMES.search(spec)):
                continue
            homes = True
            garden = garden_label(part)
            if garden and fold(head).startswith("sb"):
                # "SB „Rasa“- Piktakonių k." or a garden on its own: where is it?
                after = re.split(rf"[{_QUOTES}]", part)[-1].strip(" -–")
                target = self._garden_home(garden[0], after, district, previous)
                if target:
                    self._add_variant(target, garden)
                    places.append(_Place(target, {garden[0]}, shared_row, False))
                continue
            if _ROMAN.fullmatch(head) and base:
                head = f"{base} {head}"
            if re.fullmatch(r"\d+[A-Za-z]?", head) and previous:
                previous.extra = True  # "Rokantų k. 1, 2, 3": more house numbers
                continue
            if fold(head) in _NOTES and spec is None:
                # 'SB "Atžalynas-2", bendri': a note about the place before it.
                if previous and _NOTES[fold(head)] == "shared":
                    previous.extra = True
                continue
            notes = []
            words = head.split()
            while len(words) > 1 and fold(words[-1]) in _NOTES:
                notes.append(_NOTES[fold(words.pop())])
            match = _HEAD.fullmatch(" ".join(words))
            if not match:
                continue
            name = match.group("name")
            kind = "glž. st." if match.group("station") else None
            if match.group("type") and match.group("type").lower() in _TYPE_WORDS:
                kind = _TYPE_WORDS[match.group("type").lower()]
            hits = self.settlements(name, district, kind)
            if not hits:
                text = _RANGE.sub(" ", part)
                if previous and (streets := streets_in(text, previous.settlement, True)):
                    # "Skaidiškės (...), Minsko pl.": more streets of the previous place;
                    # "Lavoriškių k., Vilniaus g. 24": the shared containers of those houses.
                    if previous.streets is not None:
                        previous.streets |= streets
                    elif shared_row:
                        previous.streets = streets
                    previous.extra |= bool(_HOUSE_NUMBERS.search(part))
                else:
                    self.unknown.append(part)
                continue
            base = re.sub(r"\s+(I{1,3}|IV|V)$", "", hits[0].name)
            for settlement in hits:
                streets, extra = self._streets(settlement, spec)
                extra = extra or shared_row or bool(match.group("houses")) or "shared" in notes
                place = _Place(settlement, streets, extra, fallback=len(hits) > 1 and not kind)
                places.append(place)
                previous = place
        clauses = [
            (p.settlement, Clause(area.id, p.streets, fallback=p.fallback, extra=p.extra))
            for p in places
        ]
        return clauses, not homes

    def _streets(self, settlement: Settlement, spec: str | None) -> tuple[set[str] | None, bool]:
        """(streets, only some houses) for the bracket after a settlement's name."""
        if spec is None:
            return None, False
        note = _NOTES.get(fold(spec))
        if note:
            return None, note == "shared"
        text = _RANGE.sub(" ", spec)
        if _EXCLUDING.match(text):
            # "be Verslo, Pergalės g. iki 1-31": a street left out only in part stays in.
            excluded = streets_in(_PARTLY.sub(" ", spec), settlement, loose=True)
            if not excluded:
                return None, False  # only houses or a garden are left out
            return {street_key(t) for t in settlement.streets} - excluded, False
        streets = streets_in(text, settlement, loose=True)
        for part in re.split(r",", spec):
            if garden := garden_label(part):
                self._add_variant(settlement, garden)
                streets.add(garden[0])
        extra = bool(_HOUSE_NUMBERS.search(spec)) or "bendr" in fold(spec)
        return streets, extra

    def _add_variant(self, settlement: Settlement, garden: tuple[str, str]) -> None:
        key, label = garden
        self.variants[settlement.code].setdefault(key, label)

    def _garden_home(
        self, key: str, after: str, district: str | None, previous: _Place | None
    ) -> Settlement | None:
        if after:
            match = _HEAD.fullmatch(after.strip(" .,"))
            if match:
                kind = _TYPE_WORDS.get((match.group("type") or "").lower())
                hits = self.settlements(match.group("name"), district, kind)
                if len(hits) == 1:
                    return hits[0]
        if self.gardens is None:
            return None  # first pass: only gardens whose place is named
        code = (self.gardens.get(district or "") or {}).get(key)
        if code is not None:
            return next(s for s in self.index.registry.settlements if s.code == code)
        label = self.variants_label(key)
        if label:
            name = label.removeprefix("SB „").removesuffix("“")
            hits = self.settlements(name, district, None)
            if len(hits) == 1:
                return hits[0]
        return previous.settlement if previous else None

    def variants_label(self, key: str) -> str | None:
        for labels in self.variants.values():
            if key in labels:
                return labels[key]
        return None


def known_gardens(
    registry: Registry, variants: dict[int, dict[str, str]]
) -> dict[str, dict[str, int]]:
    """district -> garden key -> settlement, for gardens only one settlement lists."""
    by_code = {s.code: s for s in registry.settlements}
    found: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for code, labels in variants.items():
        for key in labels:
            found[by_code[code].district][key].add(code)
    return {
        district: {key: next(iter(codes)) for key, codes in keys.items() if len(codes) == 1}
        for district, keys in found.items()
    }


# --- TRATC: routes ---------------------------------------------------------------

_STREET_END = re.compile(r"\b(g|skg|aklg|tak|takas|al|alėja|pl|kel|kelias|a)\s*\.?\s*$", re.I)
_PART_DISTRICT = re.compile(rf"({_WORD})\s+sen\b\.?", re.U)
_ROW_DISTRICT = re.compile(rf"^\s*({_WORD})\s+(?:sen\b\.?|seniūnij\w*)\s*:", re.U)
_GARDENS_OF = re.compile(rf"^({_WORD})\s+sodai$", re.U)
# "Tučiai I ir II", "Sarakai I-II".
_NUMBERED = r"(?: i{1,3})(?:(?: ir)? i{1,3})*"
# "Ryškėnų seniūnija: ..., Žilvičiai_Sodai : Ąžuolas, Klevas": garden communities after it.
# Or "Sodų bendrijos: Alksnėnų k., Kaušėnų k.", in villages of those names.
_GARDENS = re.compile(r"(?:^|[\s_,])Sodai\s*:|\bSodų\s+bendrijos\s*:")
# "1. Plungės m.: Aronijų skg., ...  2. Sodų bendrijos: ...": numbered parts of a row.
_NUMBERED_PART = re.compile(r"(?:^|\s)\d\.\s+(?=[A-ZĄČĘĖĮŠŲŪŽ])")
# "... Žvejeliškės gatvių individualūs namai.", "Varniai gyventojai": private houses,
# residents.
_HOUSES = re.compile(r"(?:\bgatvių\s+)?\bindividualūs\s+namai\b|\bgyventojai\b")
# House numbers: "21", "106A", "5-7"; and a list of them.
_HOUSE_NO = r"\d+[A-Za-z]?(?:\s*[-–]\s*\d+[A-Za-z]?)?"
_HOUSE_NUMBERS_LIST = rf"{_HOUSE_NO}(?:\s*[;,]\s*{_HOUSE_NO})*"
# Some houses of a street, written after its name: "Luokės 106A", "Užgirių g. 21",
# "Geležinkelio g. 5; 7; 11" (Telšių r.), "Rasos 1-oji g. 5-7". Not a range in brackets:
# "Žarėnų (nuo 1 iki 45)".
_STREET_HOUSES = re.compile(rf"[^()]*?[^\W\d_]\.?\s+{_HOUSE_NUMBERS_LIST}")
# The part after such a street: more of its houses, and the place it is in ("Šaltinėlio 2,
# 4 Kveiliai").
_MORE_HOUSES = re.compile(rf"{_HOUSE_NUMBERS_LIST}(?:\s+(?P<place>[{_UPPER}].*))?")
# Where a street's part of the route starts or ends: "Laisvės g. (nuo Telšių g. iki Rietavo
# g.)", "Dariaus ir Girėno g. nuo Stoties g.".
_RANGE_START = re.compile(r"\(?\s*\b(?:nuo|iki|link)\b", re.I)


def street_range(part: str, streets_of) -> tuple[str, set[str]]:
    """A street named with the part of it a route serves: the text that names the street, and the
    streets that part starts or ends at ("Laisvės g. (nuo Telšių g. iki Rietavo g.)" ->
    "Laisvės g.", {Telšių g., Rietavo g.}). `streets_of(text)` is the streets a text names. Any
    other part is left whole, with no such streets: a range of house numbers ("Žarėnų (nuo 1 iki
    45)") is read as before."""
    match = _RANGE_START.search(part)
    if not match or not (own := streets_of(part[: match.start()])):
        return part, set()
    bounds = streets_of(part[match.start() :]) - own
    return (part[: match.start()], bounds) if bounds else (part, set())


class RouteList:
    """Reads one row of a schedule whose rows are routes of a whole municipality, with no
    eldership column:

        Žagarėlės g. miesto sen., Neries g., M. Pečkauskaitės g. (Vaisių g., Obuolių g.), ...
        Lendriškiai, Laižuva, Lėlaičiai (Tirkšlių sen.), Tučiai I ir II, SB „Linelis“
        Sedos sen: Kalnijos, Užežerė
        Telšių miesto Aukštoji, Degaičių skg., ..., Žvejeliškės gatvių individualūs namai.
        Ryškėnų seniūnija: Brazdeikiai, ..., Žilvičiai_Sodai : Ąžuolas, Klevas, Putinas

    A part is a settlement (nominative), a street of the municipality's town (`route_town`, with
    or without its type), or a garden community: "SB „Linelis“" is offered as one more choice
    in the town's street list; one after "Sodai :" is the streets named after it ("Ąžuolo Sodų
    1-oji g.", ... of Užgiriai). A name that several elderships have is the one of the
    eldership named in the row or, failing that, of the eldership most of the row's other
    settlements are in. The provider's `aliases` are its misspellings of the register's names
    (Telšių r.: "D. Poškaus" for D. Poškos g.).

    Telšių r. 2027 also names the town after some of its streets in a row of villages, and
    house numbers after a street's name (`precise`):

        Ryškėnų seniūnija: Galkančiai, ..., Išdegos Pušies g., Užgirių g. 21, Telšiai
        Viešvėnų seniūnija: ..., Mastupio g., Luokės 106A, Telšiai, Šaltinėlio 2, 4 Kveiliai

    The town's name there says whose streets they are, not the whole town (alone, it is). A
    street with house numbers is one more choice for that street next to the route of the rest
    of it (Clause.extra), as for the other readers; "4 Kveiliai" after "Šaltinėlio 2" is more
    houses of that street, of the village Kveiliai.

    A street with the part of it a route serves (Plungės r. food waste: "Laisvės g. (nuo Telšių
    g. iki Rietavo g.)", "Dariaus ir Girėno g. nuo Stoties g.") is that street; the streets the
    part starts or ends at are the route's only if it names them as streets of their own too,
    or if no route of the file does (Clause.bound). The same in a village's brackets: "Dišliai
    (Draugystės g. (nuo Pušyno g. iki Šilo g.))".

    The town's name after other parts starts a list of its streets, as at the start of a row:
    "SB „Aitvaras“, ..., Berkinėnai, Siraičiai. Telšių m.: A. Kulviečio g., ..." (Telšių r.
    2027 food waste). There it is never read as its street of that name (Telšių g.).
    """

    def __init__(self, index: Index, provider: Provider, variants: dict[int, dict[str, str]]):
        self.index = index
        self.provider = provider
        self.variants = variants
        self.town = next(
            s
            for s in index.registry.settlements
            if s.name == provider.route_town and s.abbr == "m."
        )
        self.unknown: list[str] = []
        # Rules added for the other municipalities of Telšių RATC (set by MixedRoutes): of the
        # town's streets of one name, only those of the type the row writes (of_its_type); a
        # town street rather than a village's other form (street_rather); "išskyrus" in a
        # village's brackets leaves those streets out; of villages of one name, the one with
        # the streets in brackets. Mažeikių r.'s rows have always been read without them, and
        # its data is kept as it was.
        self.precise = False

    def settlements(self, name: str) -> list[Settlement]:
        key = fold(re.sub(r"\s+(k|vs|mstl|m)\.?$", "", name.strip()))
        if not key:
            return []
        everything = self.index.registry.settlements
        hits = [s for s in everything if fold(s.name) == key]
        if not hits:
            # "Tučiai I ir II", or "Tučiai" for both.
            base = re.sub(rf"{_NUMBERED}$", "", key)
            hits = [
                s for s in everything if re.fullmatch(re.escape(base) + _NUMBERED, fold(s.name))
            ]
        if not hits:
            # A different ending ("Skuodiškės" for "Skuodiškiai"), if only one name is close.
            # Or a typo ("Padvarnikai" for "Padvarninkai").
            for close in (_near, _one_off):
                near = [s for s in everything if close(key, fold(s.name))]
                if len({s.name for s in near}) == 1:
                    return near
        if not hits and (short := re.fullmatch(r"([a-z]) (\w+)", key)):
            # "D.Palūkstis" for Didysis Palūkstis.
            pattern = re.compile(rf"{short[1]}\w* {short[2]}")
            hits = [s for s in everything if pattern.fullmatch(fold(s.name))]
        return hits

    def street_rather(self, head: str, spec: str | None, hits: list[Settlement]) -> bool:
        """ "Degaičių" in a list of streets of Telšiai is Degaičių g., not the village
        Degaičiai, and "Žarėnų (nuo 1 iki 45)" some houses of Žarėnų g.: a name that is no
        settlement's own, nor written with a settlement's type or its streets in brackets, and
        is the name of one of the town's streets."""
        key = fold(head)
        if re.search(r"\s(k|vs|mstl|m)\.?$", head) or any(fold(s.name) == key for s in hits):
            return False
        if spec and any(streets_in(spec, s, loose=True) for s in hits):
            return False
        return any(fold(t.name) == key for t in self.town.streets)

    def town_streets(self, part: str) -> set[str]:
        if self.precise:
            # "Plungės m. Žilvyčių g." (Plungės r. 2027): the town's name before its street.
            part = re.sub(rf"^{re.escape(self.town.genitive)}\s+m\.\s*(?=[{_UPPER}])", "", part)
        streets = streets_in(part, self.town, loose=True)
        match = re.fullmatch(r"(.+?)\s+(\w+)\.?", part.strip())
        if streets and self.precise:
            return self.of_its_type(part, not_inside_longer(part, streets, self.town))
        if streets or not match:
            return streets
        # A typo in a street's name ("Geldiškio skg." for "Gediškio skg."), if it has the
        # same type and only one street is that close.
        name, kind = fold(match.group(1)), fold(match.group(2))
        close = [
            t
            for t in self.town.streets
            if fold(t.abbr).startswith(kind[:3]) and _one_off(name, fold(t.name))
        ]
        return {street_key(close[0])} if len(close) == 1 else set()

    def range_of(self, part: str) -> tuple[str, set[str]]:
        """A street of the town named with the part of it the route serves (street_range)."""
        return street_range(part, self.town_streets)

    def village_streets(self, spec: str, settlement: Settlement) -> tuple[set[str], set[str]]:
        """The streets of a village a bracket names, and those where a part of one of them
        starts or ends (street_range): "Dišliai (Draugystės g. (nuo Pušyno g. iki Šilo g.))"."""

        def streets_of(text: str) -> set[str]:
            found = streets_in(text, settlement, loose=True)
            if found and self.precise:
                # "Pakerai (Rietavo Kelio g., ...)" isn't also Pakerai's Rietavo g.
                found = not_inside_longer(text, found, settlement)
            return found

        parts, bounds = [], set()
        for part in split_places(spec):
            street, bound = street_range(part, streets_of)
            parts.append(street)
            bounds |= bound
        if not bounds:
            return streets_of(spec), set()
        streets = streets_of(", ".join(parts))
        return streets, bounds - streets

    def of_its_type(self, part: str, streets: set[str]) -> set[str]:
        """Of the town's streets of one name that `part` names, those of the type it writes:
        "Ežero skg." isn't Ežero g.; without a type ("Ežero", "K. Mindaugo"), the "g.". A
        first name and its initial are one name: "P. Genio" is Prano Genio g., not P. Genio
        skg."""
        same: dict[str, list[Street]] = defaultdict(list)
        for street in self.town.streets:
            if street_key(street) in streets:
                words = fold(street.name).split()
                initials = [w[0] if w.isalpha() else w for w in words[:-1]]
                same[" ".join([*initials, words[-1]])].append(street)
        folded = f" {fold(part)} "
        result: set[str] = set()
        for name, found in same.items():
            last = name.split()[-1]
            written = [
                t
                for t in found
                if any(
                    f" {last} {spelling} " in folded
                    for spelling, kind in _STREET_TYPES.items()
                    if kind == _street_type(t)
                )
            ]
            plain = [t for t in found if _street_type(t) == "g"]
            result |= {street_key(t) for t in (written or plain or found)}
        return result

    def named_gardens(self, name: str) -> dict[int, set[str]]:
        """The streets of a garden community named in the nominative after "Sodai :", in any
        settlement: "Ąžuolo Sodų 1-oji g.", ... for Ąžuolas, "Žemaičio Sodų 1-oji g." for
        Žemaitis."""
        words = fold(name).split()
        if not words:
            return {}
        stem = re.sub(r"(?:tis|as|is|ys|us|a|e)$", "", words[-1])
        if len(stem) < 4:
            return {}
        pattern = re.compile(re.escape(stem) + r"\w{0,3} sod[ou]\b")
        found: dict[int, set[str]] = {}
        for settlement in self.index.registry.settlements:
            keys = {street_key(t) for t in settlement.streets if pattern.match(fold(t.name))}
            if keys:
                found[settlement.code] = keys
        return found

    def garden_streets(self, label: str) -> set[str]:
        """The town's streets named after a garden community: "Rasos 1-oji g." ... for SB
        „Rasa“, "Ašvos Sodo 2-oji g." for SB „Ašva“. Only numbered and "Sodo" streets: "Ašvos
        g." is an ordinary street. Telšiai: "Ramunės Sodų 1-oji g."."""
        name = fold(label.removeprefix("SB „").removesuffix("“"))
        if len(name) < 4:
            return set()
        pattern = re.compile(re.escape(name[:-1]) + r"\w{0,2}(?: sod[ou])?(?: \d+ \w+)?")
        return {
            street_key(t)
            for t in self.town.streets
            if pattern.fullmatch(fold(t.name)) and re.search(r"\d| sodo", fold(t.name))
        }

    def clauses(self, area: Area) -> tuple[list[tuple[Settlement, Clause]], bool]:
        self.unknown = []
        text = area.name
        for written, registered in self.provider.aliases:
            text = text.replace(written, registered)
        row_district = None
        if match := _ROW_DISTRICT.match(text):
            row_district = self.index.district(match.group(1))
            text = text[match.end() :]
        # "Mažeikių m.", "Telšių miesto Aukštoji, ...", "Plungės m.individualių namų: ...".
        town = rf"{re.escape(self.town.genitive)}\s+(?:m\.|miesto\b(?!\s+sen))"
        text = re.sub(rf"^\s*{town}\s*(?:individualių\s+namų\b)?\s*:?", "", text)
        text = re.sub(r"\bmiesto sen\b\.?", "", text)  # "Žagarėlės g. miesto sen."
        text = _NUMBERED_PART.sub(", ", _HOUSES.sub("", text))
        # "..., Berkinėnai, Siraičiai. Telšių m.: A. Kulviečio g., ..." (Telšių r. 2027 food
        # waste): the town's name after other parts, with a colon or without, ends the part
        # before it. Left in, the last village and the first street were one part, read as that
        # street and the town's Telšių g.
        text = re.sub(rf"\s*[.;,]\s*{town}\s*(?:individualių\s+namų\b)?\s*:?", ", ", text)
        gardens = ""
        if match := _GARDENS.search(text):
            text, gardens = text[: match.start()], text[match.end() :]

        town_streets: set[str] = set()
        # The town's streets each part names, and whether only some houses of them (`precise`):
        # a part may yet turn out to be a village's ("Šaltinėlio 2, 4 Kveiliai").
        street_parts: list[tuple[set[str], bool]] = []
        houses_of: dict[int, set[str]] = defaultdict(set)  # villages' streets, some houses
        bounds: set[str] = set()  # the town's streets a part of another street starts or ends at
        before: tuple[str, set[str]] | None = None  # the part before, if a street with houses
        town_named: list[int] = []  # where `named` has the town's name alone
        # (settlements of one name, eldership named for them, streets in brackets, whether
        # the name is the one of several numbered villages: "Viešvėnai" for Viešvėnai I and
        # II, of which another row may name one)
        named: list[tuple[list[Settlement], str | None, str | None, bool]] = []
        streets_of: dict[int, set[str]] = defaultdict(set)
        parts = [(part, False) for part in split_places(text)]
        parts += [(part, True) for part in split_places(gardens)]
        for part, in_gardens in parts:
            previous, before = before, None
            if previous and (more := _MORE_HOUSES.fullmatch(part)):
                # "Šaltinėlio 2, 4": more houses of that street; "4 Kveiliai": and the village
                # it is in, if the village has a street of that name.
                street, keys = previous
                found = [
                    (s, own)
                    for s in self.settlements(more["place"] or "")
                    if s.code != self.town.code and (own := streets_in(street, s, loose=True))
                ]
                if not more["place"] or found:
                    for settlement, own in found:
                        keys.clear()  # not the town's
                        houses_of[settlement.code] |= own
                    before = previous
                    continue
            if part.startswith("(") and part.endswith(")"):
                # "(Austelės g. ir L. Andrijausko 2;2A, Siraičiai)": streets of the place last.
                inside, _, last = part[1:-1].rpartition(",")
                if inside and self.settlements(last):
                    part = f"{last.strip()} ({inside})"
            head, _, rest = part.partition("(")
            spec = rest.rsplit(")", 1)[0] if rest else None
            head = head.strip(" .,-:")
            if fold(head).startswith(("sb ", "s b ")) and (garden := garden_label(head)):
                self.variants[self.town.code].setdefault(*garden)
                town_streets |= {garden[0]} | self.garden_streets(garden[1])
                continue
            if match := _GARDENS_OF.match(head):
                # "Kurmaičių sodai": the streets "Kurmaičių Sodo 1-oji g." ... of any settlement.
                stem = fold(match.group(1)) + " sodo"
                found = False
                for settlement in self.index.registry.settlements:
                    keys = {
                        street_key(t) for t in settlement.streets if fold(t.name).startswith(stem)
                    }
                    streets_of[settlement.code] |= keys
                    found = found or bool(keys)
                if not found:
                    self.unknown.append(part)
                continue
            hits = [] if _STREET_END.search(head) else self.settlements(head)
            if hits and self.precise and self.street_rather(head, spec, hits):
                hits = []
            if hits:
                district = row_district
                if spec and (match := _PART_DISTRICT.search(spec)):
                    district, spec = self.index.district(match.group(1)), None
                key = re.escape(fold(head))
                numbered = len(hits) > 1 and all(
                    re.fullmatch(key + _NUMBERED, fold(s.name)) for s in hits
                )
                if self.precise and spec is None and [s.code for s in hits] == [self.town.code]:
                    town_named.append(len(named))
                named.append((hits, district, spec, numbered))
                continue
            if in_gardens:
                # "Sodai : Ąžuolas": the streets "Ąžuolo Sodų 1-oji g." ... of any settlement.
                found_gardens = self.named_gardens(head)
                for code, keys in found_gardens.items():
                    streets_of[code] |= keys
                if not found_gardens:
                    self.unknown.append(part)
                continue
            street, bound = self.range_of(part)
            streets = self.town_streets(street)
            if streets:
                bounds |= bound
                some = self.precise and bool(_STREET_HOUSES.fullmatch(part))
                street_parts.append((streets, some))
                if some:
                    before = (part, streets)
            else:
                self.unknown.append(part)

        if any(keys for keys, _ in street_parts):
            # "..., Išdegos Pušies g., Užgirių g. 21, Telšiai": the town's name says whose
            # streets they are; it isn't the whole town.
            named = [n for i, n in enumerate(named) if i not in town_named]
        town_streets |= {key for keys, some in street_parts if not some for key in keys}
        houses = {key for keys, some in street_parts if some for key in keys} - town_streets
        bounds -= town_streets | houses
        # Where most of the row is: decides between villages of the same name.
        sure = [hits[0].district for hits, *_ in named if len({s.district for s in hits}) == 1]
        common = [district for district, _ in Counter(sure).most_common()]
        clauses: list[tuple[Settlement, Clause]] = []
        for hits, district, spec, numbered in named:
            fallback = numbered
            districts = {s.district for s in hits}
            if len(districts) > 1 and spec and self.precise:
                # "Kalniškiai (Giraitės g.)": the Kalniškiai that has a Giraitės g.
                streets = [s for s in hits if streets_in(spec, s, loose=True)]
                if len({s.district for s in streets}) == 1:
                    hits, districts = streets, {streets[0].district}
            if len(districts) > 1:
                wanted = district if district in districts else None
                wanted = wanted or next((d for d in common if d in districts), None)
                if wanted:
                    hits = [s for s in hits if s.district == wanted]
                else:
                    fallback = True
            for settlement in hits:
                if self.precise and spec and _EXCEPT.match(spec.strip()):
                    # "Pakerai (išskyrus Skalsos g.)": the rest of the village.
                    streets = streets_in(spec, settlement, loose=True)
                    left_out = frozenset(not_inside_longer(spec, streets, settlement))
                    clause = Clause(area.id, None, fallback=fallback, excluded=left_out)
                    clauses.append((settlement, clause))
                    continue
                streets, ends = self.village_streets(spec, settlement) if spec else (None, set())
                clauses.append((settlement, Clause(area.id, streets or None, fallback=fallback)))
                if ends:
                    # "Dišliai (Draugystės g. (nuo Pušyno g. iki Šilo g.))": Pušyno g., Šilo g.
                    clause = Clause(area.id, ends, fallback=fallback, bound=True)
                    clauses.append((settlement, clause))
        by_code = {s.code: s for s in self.index.registry.settlements}
        whole = {s.code for s, c in clauses if c.streets is None}
        for code, keys in streets_of.items():
            if keys and code not in whole:
                clauses.append((by_code[code], Clause(area.id, keys)))
        for code, keys in houses_of.items():
            if code not in whole:
                clauses.append((by_code[code], Clause(area.id, keys, extra=True)))
        if town_streets:
            clauses.append((self.town, Clause(area.id, town_streets)))
        if houses:
            clauses.append((self.town, Clause(area.id, houses, extra=True)))
        if bounds:
            clauses.append((self.town, Clause(area.id, bounds, bound=True)))
        return clauses, False

    def signature(self, area: Area) -> frozenset:
        """What the row covers, to tell whether two years' rows are the same route."""
        clauses, _ = self.clauses(area)
        return frozenset(
            (s.code, key)
            for s, c in clauses
            for key in [*(sorted(c.streets) if c.streets else [""]), *(f"-{k}" for k in c.excluded)]
        )


# --- Gargždų švara: a settlement per row ------------------------------------------------

# "Aukštkiemių k.", "Klemiškės II k.", "Saulažolių k.- (...)": the genitive and the type.
_ROW_HEAD = re.compile(r"^(?P<name>.+?)\s+(?P<type>k|vs|mstl|m)\s*\.(?=[\s(\-–]|$)", re.U)
# Rows of businesses ("įmonės", "Gobergiškės įm."), a military area, a filling station.
_NOT_HOMES_ROW = re.compile(
    r"(?i:\bįmon\w*|\bįm\.|\bpoligon\w*|\bdegalin\w*)"
    # A company, by its legal form ('Rimkų k. - UAB „Neo group“').
    r"|\b(?:UAB|AB|MB|IĮ|VšĮ|ŽŪB)\b"
)
_SHARED_ROW = re.compile(r"(?i:\bbendr\w*\s+naudojim\w*)")
_ELDERSHIP_ONLY = re.compile(rf"^\(?\s*({_WORD})\s+sen\b\.?\s*\)?$", re.U)
# "Dituvos g. (nuo Nidos g. link Priekulės m.)": the street is listed in full in every row that
# has a part of it, and the user picks the row; the streets named for the range aren't in it.
_RANGE_BRACKET = re.compile(r"\([^()]*\b(?:nuo|iki)\b[^()]*\)", re.I)
# "J. Basanavičiaus g. ( Išskyrus Basanavičiaus g. 68, ...)": a few houses left out; the
# street stays in the row.
_HOUSES_LEFT_OUT = re.compile(r"\(\s*i[sš]+kyrus\b[^()]*\d[^()]*\)", re.I)
# Whether the street where a part named in words ends is in it: "nuo Klaipėdos pusės iki
# Pervalkos g. (neįskaitant Pervalkos g.)", "nuo Pervalkos g. (įskaitant Pervalkos g.) link
# Priekulės" (2026), "nuo Pervalkos g. (įskaitant) į Klaipėdos m. pusę" (2025: the street before).
_INCLUDING = re.compile(
    r"(?P<before>[^()]*)\(\s*(?P<not>ne\s*)?[iį]skaitant\b(?P<streets>[^()]*)\)", re.I
)
_BOUNDARY = re.compile(r"\b(?:nuo|iki|link)\b", re.I)
# "Gedimino g. 17", "Smilgų g. poriniai namai": some houses of the street.
_SOME_HOUSES = re.compile(r"\b(?:g|pl|al|skg|sk|aklg|tak|kel)\s*\.?\s*\d|porin", re.I)
# Street types as the schedule writes them (folded) and as the register abbreviates them.
_STREET_TYPES = {
    "g": "g",
    "gatve": "g",
    "skg": "skg",
    "sk": "skg",
    "skr": "skg",
    "tak": "tak",
    "takas": "tak",
    "al": "al",
    "aleja": "al",
    "aklg": "aklg",
    "akl": "aklg",
    "pl": "pl",
    "a": "a",
    "kel": "kel",
    "kelias": "kel",
}
_STREET_TYPE = re.compile(rf" ({'|'.join(_STREET_TYPES)})(?: \d+ ?[a-z]?)?(?= )")


def _street_type(street: Street) -> str:
    abbr = fold(street.abbr)
    return _STREET_TYPES.get(abbr, abbr)


def typed_streets(part: str, settlement: Settlement, exact: bool = False) -> set[str]:
    """The streets of `settlement` one part of a list names ("tik Airių g.", "Gedimino sk.
    34"). Only parts with a street type: "naujoji Kalotė" isn't "Naujoji g.". `exact`:
    only names written as the register has them, no typos."""
    folded = f" {fold(part)} "
    types = {_STREET_TYPES[m.group(1)] for m in _STREET_TYPE.finditer(folded)}
    if not types:
        return set()
    found = streets_in(part, settlement, loose=True)

    def written_with_its_type(street: Street) -> bool:
        # "Gedimino g." isn't "Gedimino skg.", which streets_in can't tell apart.
        kind = _street_type(street)
        last = fold(street.name).split()[-1]
        return any(
            f" {last} {spelling} " in folded
            for spelling, same in _STREET_TYPES.items()
            if same == kind
        )

    typed = {
        street_key(t)
        for t in settlement.streets
        if street_key(t) in found and written_with_its_type(t)
    }
    if typed or found or exact:
        return typed or found
    # A typo in the name ("Moctaičių g." for "Mostaičių g."), if only one street of that type is
    # that close; if none is, other vowels ("Laukuvus g." for "Laukavos g.").
    words = fold(re.sub(r"\d.*$", "", part)).split()
    for misspelt in (_typo, _other_vowels):
        close = {
            street_key(t)
            for t in settlement.streets
            if _street_type(t) in types
            and (n := len(fold(t.name).split())) < len(words)
            and misspelt(" ".join(words[-n - 1 : -1]), fold(t.name))
        }
        if close:
            return close if len(close) == 1 else set()
    return set()


class SettlementRows:
    """Reads one row of a schedule whose rows are one settlement each, in the genitive with its
    type, then which of its streets the row is for:

        Ablingos k.
        Aukštkiemių k. - tik Airių g., Architektų a., ...       only these streets
        Aukštkiemių k. (išskyrus Aukštučių g., Gavaitės g.)    the rest of the settlement
        Girininkų k. - Judrėnų sen.                            of two villages of that name
        Kiškėnų k. - (tik SB "Tolupis")                        a garden community
        Dovilų mstl. - tik bendro naudojimo                    shared containers
        Kalotės k. - naujoji Kalotė                            a part named in words

    A row for the rest of a settlement leaves its excluded streets to the rows that name them.
    A part named in words is one more candidate row for the settlement: the user picks it by
    its name. The lists of streets leave out new streets, so a street no row names is offered
    the settlement's rows of that kind to choose from. Rows of businesses aren't homes and are
    skipped.
    """

    def __init__(self, index: Index, provider: Provider, variants: dict[int, dict[str, str]]):
        self.index = index
        self.provider = provider
        self.variants = variants
        self.places = [s for s in index.registry.settlements if s.district in provider.elderships]
        self.unknown: list[str] = []

    def settlements(self, name: str, abbr: str | None) -> list[Settlement]:
        key = fold(name)
        hits = [s for s in self.places if key in (fold(s.genitive), fold(s.name))]
        if not hits:
            # A typo ("Gargdždų m.", "Klipčšių k."), if only one name is that close.
            near = [s for s in self.places if _typo(key, fold(s.genitive))]
            if len({s.genitive for s in near}) == 1:
                hits = near
        typed = [s for s in hits if abbr and s.abbr == f"{abbr}."]
        return typed or hits

    def street(self, part: str, settlement: Settlement) -> set[str]:
        return typed_streets(part, settlement)

    def streets(self, text: str, settlement: Settlement, where: str) -> tuple[set[str], list]:
        """The streets a list names, and its gardens (variant key, label). Parts that look like
        a street but name none of the settlement's are reported."""
        keys: set[str] = set()
        gardens: list[tuple[str, str]] = []
        for part in re.split(r"[,;()]", text):
            part = part.strip(" .-–:")
            if not part:
                continue
            if garden := garden_label(part):
                gardens.append(garden)
                continue
            found = self.street(part, settlement)
            keys |= found
            if not found and _STREET_TYPE.search(f" {fold(part)} "):
                self.unknown.append(f"{where}: {part[:60]}")
        return keys, gardens

    def row_clauses(self, area: Area, settlement: Settlement, spec: str, shared: bool) -> list:
        """What one row says about `settlement`, from the text after its name."""
        where = f"{settlement.genitive} {settlement.abbr}"
        if fold(spec).startswith("nuo "):
            # "nuo Klaipėdos pusės iki Pervalkos g.": a part named in words. The street where it
            # ends is in it or not: "(neįskaitant Pervalkos g.)", "nuo Pervalkos g. (įskaitant)".
            left_out: set[str] = set()
            named: set[str] = set()
            some: set[str] = set()  # streets of which the part includes only some houses
            reported = len(self.unknown)
            for match in _INCLUDING.finditer(spec):
                written = match["streets"].strip() or _BOUNDARY.split(match["before"])[-1]
                for item in re.split(r"[,;]", written):
                    houses = bool(_SOME_HOUSES.search(item))
                    keys, _ = self.streets(item, settlement, where)
                    if not match["not"]:
                        (some if houses else named).update(keys)
                    elif not houses:
                        # Only some houses left out ("Pervalkos g. 2-10"): the street stays.
                        left_out |= keys
            if (
                _INCLUDING.search(spec)
                and len(self.unknown) == reported
                and not (left_out or named or some or _SOME_HOUSES.search(spec))
            ):
                self.unknown.append(f"{where}: {spec[:60]}")
            left = frozenset(left_out - named)
            whole = Clause(area.id, None, extra=shared, excluded=left, part=True)
            return (
                [whole]
                + ([Clause(area.id, named, extra=shared)] if named else [])
                + ([Clause(area.id, some - named, extra=True)] if some - named else [])
            )
        text = _HOUSES_LEFT_OUT.sub(" ", _RANGE_BRACKET.sub(" ", spec))
        before, after = text, None
        if match := _EXCEPT.search(text):
            before = text[: match.start()]
            # Streets left out only in part ("Smilgų g. poriniai namai") stay in the row.
            after = ",".join(
                p for p in re.split(r"[,;()]", text[match.end() :]) if not _SOME_HOUSES.search(p)
            )
        named, gardens = self.streets(before, settlement, where)
        excluded, gardens_out = self.streets(after, settlement, where) if after else (set(), [])
        # Garden communities are choices next to the streets: 'Kiškėnų k. - (tik SB "Tolupis")',
        # or the gardens a list of streets names ('..., Žvejų g., SB "Minija"').
        for key, label in gardens + gardens_out:
            self.variants[settlement.code].setdefault(key, label)
        mine = {key for key, _ in gardens}
        if named or (mine and after is None):
            # "Gargždų m. - (..., Žiburių g., išskyrus Rasos g., ...)"
            return [Clause(area.id, (named - excluded) | mine, extra=shared)]
        if after is not None:
            # "Dituvos k. (išskyrus Žiemos g., ...)", 'Kiškėnų k. - (išskyrus SB "Tolupis")'.
            excluded |= {key for key, _ in gardens_out}
            rest = Clause(area.id, None, extra=shared, excluded=frozenset(excluded))
            return [rest] + ([Clause(area.id, mine, extra=shared)] if mine else [])
        if _STREET_TYPE.search(f" {fold(text)} "):
            return [Clause(area.id, set(), extra=shared)]  # streets we don't recognise
        # "naujoji Kalotė", "tik bendro naudojimo", or nothing: the whole settlement.
        return [Clause(area.id, None, extra=shared)]

    def clauses(self, area: Area) -> tuple[list[tuple[Settlement, Clause]], bool]:
        """Returns the clauses and whether the row is for something other than homes."""
        self.unknown = []
        text = clean_text(area.name)
        if _NOT_HOMES_ROW.search(text):
            return [], True
        shared = bool(_SHARED_ROW.search(text))
        head = _ROW_HEAD.match(text)
        if not head:
            # 'SB "Vaiteliai" (Bendro naudojimo konteineriai)': the garden of the village of its
            # name.
            garden = garden_label(text) if fold(text).startswith("sb ") else None
            hits = self.settlements(garden[1][4:-1], None) if garden else []
            if garden and len(hits) == 1:
                self.variants[hits[0].code].setdefault(*garden)
                return [(hits[0], Clause(area.id, {garden[0]}, extra=shared))], False
            self.unknown.append(text[:80])
            return [], False
        hits = self.settlements(head.group("name"), head.group("type"))
        if not hits:
            self.unknown.append(head.group(0))
            return [], False
        spec = text[head.end() :].strip(" -–:")
        if match := _ELDERSHIP_ONLY.match(spec):
            district = self.index.district(match.group(1))
            hits = [s for s in hits if s.district == district]
            if not hits:
                self.unknown.append(text[:80])
            return [(s, Clause(area.id, None, extra=shared)) for s in hits], False
        return [(s, c) for s in hits for c in self.row_clauses(area, s, spec, shared)], False


# --- Tauragės RATC: routes in sections -----------------------------------------------------

# "Šimkaičių sen.:", "JURBARKŲ SENIŪNIJA:", "JURBARKO MIESTO SENIŪNIJA:", "JURBARKŲ SENIŪNIJA",
# "Žemaičių Kalvarijos sen.:".
_SECTION = re.compile(
    rf"\b({_WORD}(?:\s+{_WORD})?(?:\s+(?i:miesto))?)\s+(?i:sen\b\.?|seniūnija\b)\s*:?", re.U
)
# Villages of one name, numbered: "Jokūbaičių I ir II k.", "Skirsnemuniškių I, II ir III k.".
_NUMERALS = r"I{1,3}(?:\s*(?:,|ir)\s*I{1,3})*"
_SETTLEMENT_TYPES = {"k": "k.", "vs": "vs.", "mstl": "mstl.", "m": "m."}
# A settlement or a street with its type, and house numbers: "Paalsio II k.", "Ryto g.15",
# "Lauko g 2B", "Pušų 14", "Jurbarkas".
_SECTION_ITEM = re.compile(
    rf"(?P<name>.+?)(?:\s+(?P<numerals>{_NUMERALS}))?"
    r"(?:\s+(?P<type>k|vs|mstl|m|g|al|pl|skg|aklg|tak|a)\b\.?)?"
    r"(?:\s*(?P<houses>\d+\s*[A-Za-z]?(?:\s*[,;]\s*\d+\s*[A-Za-z]?)*))?",
    re.U,
)
# Where a street's house numbers start, after its type: "Vytauto g. 2-3, ..." (the item's
# `houses` don't take a hyphen, "3").
_AFTER_TYPE = re.compile(r"\b(?:g|al|pl|skg|aklg|tak|a)\b\.?\s*(?=\d)")


def _houses_written(part: str, houses: str | None) -> str | None:
    """The text of the house numbers of a street's part: after the street's type, else as the
    item read them ("Pušų 14")."""
    found = list(_AFTER_TYPE.finditer(part))
    return part[found[-1].end() :] if found else houses


# More houses of the street before it, in a list: "15", "2B", and a house with its flat after a
# hyphen ("47-6": house 47, flat 6, as a flat's address is written; "34A-1"). Šakių r.'s 2027
# glass file lists "Vytauto g.1, 2-3, 3, ...". A range of houses ("11-17") is some houses too.
_HOUSE = re.compile(r"\d+\s*[A-Za-z]?(?:\s*-\s*\d+\s*[A-Za-z]?)?")
# The spellings of the publisher, as the register writes them: "Kalnėnų kaimas", "Jurbarko
# miestas", "Skirsnemunės mst.", "Pilies I k,", "Jokūbaičių k. I (...)".
_SPELLINGS = (
    (re.compile(r"\bkaima[si]\b", re.I), "k."),
    (re.compile(r"\bmiestas\b", re.I), "m."),
    (re.compile(r"\bmst\.(?=\s|,|$)"), "mstl."),
    (re.compile(r"\b(k|vs|mstl|m)(?=\s*[,;]|\s*$)"), r"\1."),
    (re.compile(r"\b(k|vs|mstl|m)\.\s+(I{1,3})(?=\s*[(,;]|\s*$)"), r"\2 \1."),
)


def _section_parts(text: str) -> list[str]:
    """Splits a list at the commas and semicolons between places, not those inside brackets or
    between numerals ("Skirsnemuniškių I, II ir III k."), and where a comma is missing before a
    capital: after a type, a bracket or a house number ("Motiškių k. Eimučių k.", "Rukšnių k.
    Piliakalnio g. Vajotų k.", "(Vytauto Didžiojo g.) Naujasodžių k.", "Lauko g 2B Jurbarkų
    k.")."""
    parts: list[str] = []
    depth, start = 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth:
            continue
        elif ch in ",;" and not re.match(rf"\s*{_NUMERALS}\b", text[i + 1 :]):
            parts.append(text[start:i])
            start = i + 1
        elif (
            ch.isspace()
            and re.search(r"(?:\b(?:k|vs|mstl|m|g)\.|\)|\b\d+[A-Za-z]?)$", text[start:i])
            and re.match(rf"\s*[{_UPPER}]", text[i:])
        ):
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p.strip(" ,;:") for p in parts if p.strip(" ,;:.")]


@dataclass(eq=False)
class _Stop:
    """What one route says about one settlement."""

    settlement: Settlement
    streets: set[str] | None = None  # None: the whole settlement
    houses: set[str] = field(default_factory=set)  # streets of which only some houses
    excluded: set[str] = field(default_factory=set)
    # Streets where the route's part of another street starts or ends (street_range).
    bounds: set[str] = field(default_factory=set)
    # The numbers of the houses of `houses` (house_numbers); None: some houses not kept.
    numbers: dict[str, set[str] | None] = field(default_factory=dict)

    def add(self, keys: set[str], houses: bool, numbers: frozenset[str] | None = None) -> None:
        """`numbers`: the numbers of the houses, if `houses` and the reader keeps them."""
        if not keys:
            return
        if self.streets is None:
            self.streets = set()
        if houses:
            self.houses |= keys
            self.streets -= keys
            for key in keys:
                known = self.numbers.get(key, set())
                self.numbers[key] = None if known is None or not numbers else known | numbers
        else:
            self.streets |= keys

    def clauses(self, area_id: str) -> list[Clause]:
        if self.streets is None:
            return [Clause(area_id, None, excluded=frozenset(self.excluded))]
        result = [Clause(area_id, set(self.streets))] if self.streets else []
        if houses := self.houses - self.streets:
            numbers = frozenset(
                (key, number) for key in houses for number in self.numbers.get(key) or ()
            )
            result.append(Clause(area_id, houses, extra=True, numbers=numbers))
        if bounds := self.bounds - self.streets - self.houses:
            result.append(Clause(area_id, bounds, bound=True))
        # Only streets we don't recognise: some of the settlement, not the whole.
        return result or [Clause(area_id, set())]


class SectionRoutes:
    """Reads one row of a schedule whose rows are routes through several elderships, each
    named before its settlements (genitive with the type, or nominative), and through streets
    of the municipality's town (`section_town`):

        Jurbarko m., privačių namų konteineriai gatvėse: Dainių g., Eglių g., ...
        Jurbarkų sen.: Jurbarkų k., Dainių k. (Užtvankos g., Vakaro g.), Klišių k. (Eržvilko g.
        14), Naujasodžių k. (išskyrus Kauno g. 99, ...; Obelų g., Dariaus ir Girėno g.)
        Skirsnemunės sen.: Skirsnemunės mstl., Skirsnemuniškių I, II ir III k.
        JURBARKO MIESTO SENIŪNIJA: Jurbarkas, Ryto g.15,16; Lauko g. 20, 22, 24
        JURBARKŲ SENIŪNIJA: Naujasodžių kaimas Dariaus ir Girėno g. 138a, 103; Kauno g.

    A settlement is looked up in its eldership only. Streets in brackets or after its name are
    the only ones of the route; with house numbers, the route is one more choice for that street
    next to the route of the rest of it; "išskyrus" leaves streets to the routes that name them
    (only some houses left out: the street stays). Streets named before any settlement in the
    town's section are the town's. A street with the part of it the route serves ("Dariaus ir
    Girėno g. nuo Stoties g.", "Santakos k. (tik Vienkiemių g. iki Vilties g.)") is that street;
    the streets the part starts or ends at are bounds, as for RouteList (Clause.bound). A
    bracket without a street ("Naukaimio k. (Vadžgirys)") tells villages of one name apart,
    which the eldership already does, or `Provider.aliases`.

    A village the row puts in another eldership ("Viešvilės sen.: Kazikėnų k.", of Smalininkų
    sen.) is the only one of that name, if no row of its kind names it in its own eldership
    (`prepare`): if one does, the other is a place the register doesn't know.
    """

    # Set by MixedRoutes (Telšių RATC): a street named only inside a longer one's name isn't
    # read ("Europos parko al." isn't also Parko al.). The other readers keep theirs as it was.
    precise = False
    # A settlement or a street with its type and house numbers: a reader of its own may know
    # more types (pratc.Places).
    item = _SECTION_ITEM
    # Whether to keep the numbers of some houses of a street (Clause.numbers), for
    # tratc.gained_places: the readers that write some houses as the house number "0" (mark)
    # then write each as a number of its own, read back by `numbers`. Off, they read as before.
    numbering = False
    _marks: dict[str, str] = {}  # noqa: RUF012 (set per row by clauses)

    def mark(self, houses: str) -> str:
        """Some houses of a street, as the house number that stands for them in a route's text:
        "0"; when `numbering`, a number of their own ("00", "01", ...; no house number
        starts with 0) that `numbers` reads back as `houses`."""
        if not self.numbering:
            return "0"
        token = f"0{len(self._marks)}"
        self._marks = {**self._marks, token: houses}
        return token

    def numbers(self, text: str | None) -> frozenset[str] | None:
        """The house numbers a part writes (house_numbers), its marks read back; None when not
        `numbering`, or when it writes none, or a "0" no mark gave: which houses isn't known."""
        if not self.numbering or not text:
            return None
        written = re.sub(r"\b0\d+\b", lambda m: f" {self._marks.get(m[0], m[0])} ", text)
        found = house_numbers(written)
        return found if found and "0" not in found else None

    def __init__(self, index: Index, provider: Provider, variants: dict[int, dict[str, str]]):
        self.index = index
        self.provider = provider
        self.variants = variants
        self.town = next(
            s
            for s in index.registry.settlements
            if s.name == provider.section_town and s.abbr == "m."
        )
        # "Jurbarko m., privačių namų konteineriai gatvėse:"
        self.town_mark = re.compile(rf"\b{re.escape(self.town.genitive)}\s+m\.\s*(?:,[^,:]*)?:")
        # Towns whose routes name the streets of private houses (build_locations).
        self.towns_by_street = {self.town.code}
        self.unknown: list[str] = []
        # Settlements the rows of each kind name in their own eldership; None before prepare.
        self.named: dict[str, set[int]] | None = None
        self.kind = ""  # of the row being read

    def prepare(self, areas: list[Area]) -> None:
        """First pass: the settlements the rows of each kind name in their own eldership."""
        named: dict[str, set[int]] = defaultdict(set)
        for area in areas:
            named[area.kind] |= {s.code for s, _ in self.clauses(area)[0]}
        self.named = named

    def settlements(
        self, name: str, numerals: str | None, kind: str | None, district: str
    ) -> list[Settlement]:
        names = [f"{name} {n}" for n in re.findall(r"I{1,3}", numerals)] if numerals else [name]
        hits: list[Settlement] = []
        for one in names:
            key = fold(one)
            if numerals:
                # Only the same number: "Balnių I" is near "Balnių II" to Index.candidates.
                found = [s for s in self.index.by_name.get(key, []) if s.district == district]
                if not found and one.endswith(" I"):
                    # "Balnių I ir II k.": the register calls the first one Balniai.
                    plain = self.index.by_name.get(fold(one[:-2]), [])
                    found = [s for s in plain if s.district == district]
            else:
                found = self.index.candidates(one, district, strict=True)
            if not found:
                # A typo ("Batraitiškės k." for "Baltraitiškės"), if only one name is that close.
                found = [
                    s
                    for s in self.index.registry.settlements
                    if s.district == district
                    and (_one_off(key, fold(s.genitive)) or _one_off(key, fold(s.name)))
                ]
                found = found if len({s.code for s in found}) == 1 else []
            if not found and self.named is not None:
                # In another eldership: the only one of that name, if no row names it in its own.
                elsewhere = [
                    s
                    for s in self.index.by_name.get(key, [])
                    if s.district in self.provider.elderships
                ]
                if len(elsewhere) == 1 and elsewhere[0].code not in self.named[self.kind]:
                    found = elsewhere
            abbr = _SETTLEMENT_TYPES.get(kind or "")
            # A town is "m." or "mstl.": "Smalininkų mstl." is Smalininkai m., not the village.
            wanted = {"m.": ("m.", "mstl."), "mstl.": ("mstl.", "m.")}.get(abbr or "", (abbr,))
            typed = next((t for a in wanted if (t := [s for s in found if s.abbr == a])), [])
            hits += typed or found
        return list({s.code: s for s in hits}.values())

    def streets(
        self, settlement: Settlement, part: str, name: str, kind: str | None, loose: bool = True
    ) -> set[str]:
        """The streets of `settlement` a part names: "Ryto g.15", "Pušų 14", "Putinų g." (a
        different ending of Putino g., if only one street is that close). Not `loose`, only the
        name as it is: "Smukučiai" (a part of Jurbarkas) isn't Smukučių g."""
        found = typed_streets(part, settlement) if kind else streets_in(name, settlement, True)
        if found and self.precise:
            found = not_inside_longer(part, found, settlement)
        if found or not loose:
            return found
        key = fold(name)
        close = {
            street_key(t)
            for t in settlement.streets
            if (_near(key, fold(t.name)) or _one_off(key, fold(t.name)))
            and (not kind or _street_type(t) == _STREET_TYPES.get(kind))
        }
        return close if len(close) == 1 else set()

    def ranged(self, settlement: Settlement, part: str) -> tuple[str, set[str]]:
        """A street of `settlement` named with the part of it the route serves (street_range):
        "Dariaus ir Girėno g. nuo Stoties g." is Dariaus ir Girėno g.; Stoties g. gets the route
        only if no route of its kind names it as a street of its own (Clause.bound)."""

        def streets_of(text: str) -> set[str]:
            found = typed_streets(text, settlement)
            if found and self.precise:
                found = not_inside_longer(text, found, settlement)
            return found

        text, bounds = street_range(part, streets_of)
        return text.strip(" ,;:"), bounds

    def street_parts(
        self,
        targets: list[_Stop],
        part: str,
        head: str,
        name: str,
        kind: str | None,
        houses: bool,
        ranged: str | None = None,
    ) -> list[tuple[_Stop, set[str], bool, set[str], frozenset[str] | None]]:
        """What a street of a section says about each settlement it may be of (`targets`): the
        streets (`head`, its `name`, `kind` and whether `houses` follow, as the reader reads the
        part), whether only some houses of them, the streets where the route's part of them
        starts or ends (street_range, Clause.bound), and the houses' numbers (`numbers`):
        "Dariaus ir Girėno g. nuo Stoties g." is Dariaus ir Girėno g., with Stoties g. a bound;
        a range of house numbers ("Stoties g. nuo 5 iki 20") is read as the reader reads the
        part. `ranged`: the part as the file writes it, where the reader has written its range
        otherwise (aratc.Routes).

        The readers of sections with a copy of `section` of their own share this, so a street's
        range is read the same way whichever reader reads its file."""
        loose = bool(kind or houses)
        found = []
        for target in targets:
            street, bounds = self.ranged(target.settlement, ranged or part)
            item = self.item.fullmatch(street) if bounds else None
            if item:
                some, written = bool(item["houses"]), _houses_written(street, item["houses"])
                keys = self.streets(target.settlement, street, item["name"], item["type"], True)
            else:
                some, bounds = houses, set()
                own = self.item.fullmatch(head)
                written = _houses_written(head, own and own["houses"])
                keys = self.streets(target.settlement, head, name, kind, loose)
            found.append((target, keys, some, bounds, self.numbers(written) if some else None))
        return found

    @staticmethod
    def add_streets(
        found: list[tuple[_Stop, set[str], bool, set[str], frozenset[str] | None]],
        stops: list[_Stop],
    ) -> list[tuple[_Stop, set[str]]]:
        """Gives each settlement the streets street_parts found of it (and puts it in `stops`).
        The streets found, for house numbers after them."""
        for target, keys, some, bounds, numbers in found:
            if not keys:
                continue
            target.add(keys, some, numbers)
            target.bounds |= bounds
            if target not in stops:
                stops.append(target)
        return [(target, keys) for target, keys, *_ in found if keys]

    def clauses(self, area: Area) -> tuple[list[tuple[Settlement, Clause]], bool]:
        self.unknown = []
        self.kind = area.kind
        self._marks = {}
        text = clean_text(area.name)
        for written, registered in self.provider.aliases:
            text = text.replace(written, registered)
        for pattern, replacement in _SPELLINGS:
            text = pattern.sub(replacement, text)
        marks = []
        for m in _SECTION.finditer(text):
            name, start = m.group(1), m.start(1)
            district = self.index.district(name)
            if district not in self.provider.elderships and " " in name:
                # Of two words, an eldership's name is only the second ("Babrungo"), unless both
                # are ("Žemaičių Kalvarijos").
                rest = name.split(maxsplit=1)[1]
                district, start = self.index.district(rest), start + name.index(rest)
            marks.append((start, m.end(), district))
        marks += [(m.start(), m.end(), self.town.district) for m in self.town_mark.finditer(text)]
        marks.sort()
        lead = text[: marks[0][0]] if marks else text
        if lead.strip(" .,;:"):
            self.unknown.append(lead.strip()[:80])
        stops: list[_Stop] = []
        for i, (start, end, district) in enumerate(marks):
            until = marks[i + 1][0] if i + 1 < len(marks) else len(text)
            if district in self.provider.elderships:
                stops += self.section(district, text[end:until])
            else:
                self.unknown.append(text[start:end])
        return [(s.settlement, c) for s in stops for c in s.clauses(area.id)], False

    def section(self, district: str, text: str) -> list[_Stop]:
        """The settlements of one eldership's section, and their streets."""
        stops: list[_Stop] = []
        current: list[_Stop] = []  # the settlement the streets after it belong to
        last: list[tuple[_Stop, set[str]]] = []  # the last street, for house numbers after it
        for part in _section_parts(text):
            head, _, rest = part.partition("(")
            spec = rest.rsplit(")", 1)[0] if rest else None
            head = head.strip(" ,;:")
            if spec is not None and "isvez" in fold(spec):
                spec = None  # "(atliekos išvežamos į Pašilio g. ...)": where the waste is taken
            if _HOUSE.fullmatch(head):
                # "Dariaus ir Girėno g. 138a, 103": more houses of that street.
                for stop, keys in last:
                    stop.add(keys, houses=True, numbers=self.numbers(head))
                continue
            match = _SECTION_ITEM.fullmatch(head)
            name, numerals, kind = match.group("name", "numerals", "type") if match else ("",) * 3
            houses = bool(match and match.group("houses"))
            places: list[Settlement] = []
            if match and (kind in _SETTLEMENT_TYPES or numerals or not (kind or houses)):
                places = self.settlements(name, numerals, kind, district)
            if match and not places and kind not in _SETTLEMENT_TYPES:
                # A street of the settlement before it, or of the town in its own section.
                targets = current
                if not targets and district == self.town.district:
                    town = next((s for s in stops if s.settlement is self.town), None)
                    targets = [town or _Stop(self.town)]
                # Only a name written as a street is matched loosely.
                found = self.street_parts(targets, part, head, name, kind, houses)
                if any(keys for _, keys, *_ in found):
                    last = self.add_streets(found, stops)
                    continue
                if kind == "g":
                    # "Raudonėnų g." for the village Raudonėnai.
                    places = self.settlements(name, None, None, district)
            if not places:
                self.unknown.append(f"{district} sen.: {head[:60]}")
                current, last = [], []
                continue
            current, last = [_Stop(s) for s in places], []
            stops += current
            if spec is not None:
                self.spec(current, spec)
        return stops

    def spec(self, stops: list[_Stop], spec: str) -> None:
        """A bracket after a settlement's name: its streets, houses, or streets left out."""
        excluding = bool(_EXCEPT.match(spec.strip()))
        text = _EXCEPT.sub("", spec, count=1) if excluding else spec
        last: list[tuple[_Stop, set[str]]] = []
        for part in _section_parts(text):
            if _HOUSE.fullmatch(part):
                for stop, keys in [] if excluding else last:
                    stop.add(keys, houses=True, numbers=self.numbers(part))
                continue
            match = _SECTION_ITEM.fullmatch(part)
            if not match or not (_STREET_TYPE.search(f" {fold(part)} ") or match["houses"]):
                continue  # "(Vadžgirys)": which of two villages, not a street
            houses = bool(match["houses"])
            last = []
            for stop in stops:
                street, item, bounds = part, match, set()
                if not excluding:
                    # "Draugystės g. (nuo Pušyno g. iki Šilo g.)": the street before "nuo".
                    street, bounds = self.ranged(stop.settlement, part)
                    item = _SECTION_ITEM.fullmatch(street) if bounds else None
                    if not item:
                        street, item, bounds = part, match, set()
                keys = self.streets(stop.settlement, street, item["name"], item["type"])
                if not keys:
                    where = f"{stop.settlement.genitive} {stop.settlement.abbr}"
                    self.unknown.append(f"{where}: {part[:60]}")
                elif excluding:
                    # Only some houses left out: the rest of the street stays in the route.
                    stop.excluded |= set() if houses else keys
                else:
                    numbers = self.numbers(_houses_written(street, item["houses"]))
                    stop.add(keys, bool(item["houses"]), numbers)
                    stop.bounds |= bounds
                    last.append((stop, keys))

    def signature(self, area: Area) -> frozenset:
        """What the row covers, to tell whether two years' rows are the same route."""
        clauses, _ = self.clauses(area)
        return frozenset(
            (s.code, key, c.extra)
            for s, c in clauses
            for key in [*(sorted(c.streets) if c.streets else [""]), *(f"-{k}" for k in c.excluded)]
        )


# An eldership's section of a route: "Šateikių sen.:", "Žemaičių Kalvarijos sen.:".
_SECTIONED = re.compile(rf"\b{_WORD}(?:\s+(?i:miesto))?\s+sen\.\s*:", re.U)


class MixedRoutes:
    """Routes of both shapes in one provider's files, each read by the reader of its shape:
    those in elderships' sections ("Šateikių sen.: Aleksandravo k., ...", the mixed waste files
    of Plungės r. and Rietavo sav.) by SectionRoutes, lists of places ("Paežerė, Grumbliai,
    Tarvainiai (Miško g., ...)", their packaging files) by RouteList.

    No town gets "no pickup" for a street no route names (build_locations): those of Telšiai
    left out of the file include streets of private houses (Išdegos Pušies g., Džiugailės g.),
    and none of the files lists the apartment buildings' streets. The app offers the town's
    routes instead. Not for the kinds the provider's routes list by street (Provider.
    listed_kinds, TRATC's food waste): a street none of their routes names has none."""

    towns_by_street: set[int] = set()

    def __init__(self, routes: RouteList, sections: SectionRoutes):
        self.routes = routes
        self.routes.precise = True
        self.sections = sections
        self.sections.precise = True
        self.unknown: list[str] = []

    def reader(self, area: Area) -> RouteList | SectionRoutes:
        return self.sections if _SECTIONED.search(area.name) else self.routes

    @property
    def numbering(self) -> bool:
        """SectionRoutes.numbering, of the reader of sections (RouteList keeps no numbers)."""
        return self.sections.numbering

    @numbering.setter
    def numbering(self, value: bool) -> None:
        self.sections.numbering = value

    def prepare(self, areas: list[Area]) -> None:
        self.sections.prepare([a for a in areas if self.reader(a) is self.sections])

    def clauses(self, area: Area) -> tuple[list[tuple[Settlement, Clause]], bool]:
        reader = self.reader(area)
        found = reader.clauses(area)
        self.unknown = reader.unknown
        return found

    def signature(self, area: Area) -> frozenset:
        return self.reader(area).signature(area)


def resolve(clauses: list[Clause], simplify: bool = False) -> dict | None:
    """Turns everything the rows say about one settlement into what the app needs.

    `simplify`: a settlement split by street whose streets all lead to the same row gets that
    row directly, so the app doesn't ask for a street for nothing."""
    if not clauses:
        return None
    extras = [c for c in clauses if c.extra]
    clauses = [c for c in clauses if not c.extra]
    named = [c for c in clauses if not c.fallback]
    bounds = [c for c in named if c.bound]
    named = [c for c in named if not c.bound]
    whole = sorted({c.area_id for c in named if c.streets is None})
    by_street: dict[str, set[str]] = defaultdict(set)
    for c in named:
        for key in c.streets or ():
            by_street[key].add(c.area_id)
    for c in bounds:
        # A street a row names only where its part of another street starts or ends: that
        # row's, unless a row names it as a street of its own ("Laisvės g. (nuo Telšių g. iki
        # Rietavo g.)" next to "Rietavo g." in another row) or has the whole settlement
        # ("Papušynės k. Žalioji g. 1-17 (nuo Vizbutų g. iki Šilalės g.)" next to a row of
        # all of Papušynė, which has Šilalės g. too).
        for key in c.streets or ():
            if not any(
                key in (n.streets or ()) or (n.streets is None and key not in n.excluded)
                for n in named
            ):
                by_street[key].add(c.area_id)
    for c in named:
        for key in c.excluded:
            by_street.setdefault(key, set())  # so the row of the whole doesn't apply to it
    for c in named:
        for key in c.excluded if c.part else ():
            # "nuo Klaipėdos pusės iki Pervalkos g. (neįskaitant Pervalkos g.)": the other parts.
            if not by_street[key]:
                by_street[key] = {
                    n.area_id for n in named if n.streets is None and key not in n.excluded
                }
    fallback = sorted({c.area_id for c in clauses if c.fallback}) or sorted(
        {c.area_id for c in named if c.rest}
    )
    # Rows limited to streets we couldn't recognise: better than nothing if no other row applies.
    unknown = sorted({c.area_id for c in named if c.streets is not None and not c.streets})

    if extras:
        # Rows for some houses only (shared containers, house numbers): one more choice next to
        # the row that would apply otherwise.
        street_rows = set().union(*by_street.values()) if by_street else set()
        others = set(whole) or set(fallback) or street_rows or set(unknown)
        for c in extras:
            for key in c.streets or ():
                by_street[key] = (by_street.get(key) or set(others)) | {c.area_id}
        loose = {c.area_id for c in extras if not c.streets}
        if loose and whole:
            whole = sorted(set(whole) | loose)
        elif loose and fallback:
            fallback = sorted(set(fallback) | loose)
        elif loose and not by_street:
            unknown = sorted(set(unknown) | loose)

    result: dict = {}
    if by_street:
        result["streets"] = {k: sorted(v) for k, v in sorted(by_street.items())}
    if len(whole) == 1:
        result["area"] = whole[0]
    elif len(whole) > 1:
        result["candidates"] = whole
    elif len(fallback) == 1:
        result["area"] = fallback[0]
    elif len(fallback) > 1:
        result["candidates"] = fallback
    elif not by_street and len(unknown) == 1:
        result["area"] = unknown[0]
    elif not by_street and len(unknown) > 1:
        result["candidates"] = unknown
    if simplify and set(result) == {"streets"}:
        rows = {row for rows in result["streets"].values() for row in rows}
        if len(rows) == 1:
            result = {"area": rows.pop()}
    if simplify and "area" in result and "streets" in result:
        # A garden named in the row of its village: no need to ask for the street.
        if all(rows == [result["area"]] for rows in result["streets"].values()):
            del result["streets"]
    return result or None


def build_locations(
    registry: Registry, areas: list[Area], provider: Provider | None = None
) -> tuple[list[dict], dict]:
    """Locations of the settlements `areas` serve. With `provider`, only settlements of its
    elderships, linked only to its rows."""
    index = Index(registry)
    per_settlement: dict[int, dict[Kind, list[Clause]]] = defaultdict(lambda: defaultdict(list))
    variants: dict[int, dict[str, str]] = defaultdict(dict)
    whole_rules: dict[Kind, list[tuple[str, set[int], str]]] = defaultdict(list)
    unmatched: list[str] = []
    unknown_parts: list[str] = []  # place-list rows: names that are no settlement we know
    served: set[str] = set()
    place_lists = bool(provider and provider.place_lists)
    routes = RouteList(index, provider, variants) if provider and provider.route_town else None
    rows = (
        SettlementRows(index, provider, variants) if provider and provider.settlement_rows else None
    )
    sections = (
        SectionRoutes(index, provider, variants) if provider and provider.section_town else None
    )
    # A provider's own reader (Provider.reader), e.g. sratc.Blocks, aratc.Routes.
    own = provider.reader(index, provider, variants) if provider and provider.reader else None
    # Both: rows of either shape (MixedRoutes).
    mixed = MixedRoutes(routes, sections) if routes and sections else None
    # Towns whose routes name every street with a pickup (SectionRoutes and aratc.Routes).
    towns_by_street = getattr(mixed or sections or own, "towns_by_street", set())
    # Readers of rows that cover the whole municipality, without an eldership column.
    municipal = mixed or routes or rows or sections or own
    reader = PlaceList(index, provider, variants, None) if provider and place_lists else None
    kinds = list(provider.kinds) if provider else KINDS
    if reader:
        # First pass: where the garden communities are, from rows that say so.
        for area in areas:
            reader.clauses(area)
        reader.gardens = known_gardens(registry, variants)
    if sections:
        (mixed or sections).prepare(areas)
    if own:
        own.prepare(areas)

    by_id = {area.id: area for area in areas}
    for area in areas:
        wholes: list = []
        skipped = False
        if area.listed is not None:
            found = listed_places(registry, area, variants)
            if not found:
                unmatched.append(f"{area.kind}: {area.name[:80]} ({area.district} sen.)")
                skipped = True
            if area.kind == "household" and (district := index.district(area.district or "")):
                served.add(district)
        elif municipal:
            found, skipped = municipal.clauses(area)
            unknown_parts += [f"{area.kind}: {part[:80]}" for part in municipal.unknown]
            served |= provider.elderships
        elif reader:
            found, skipped = reader.clauses(area)
            unknown_parts += [
                f"{area.kind}: {part[:80]} ({area.district} sen.)" for part in reader.unknown
            ]
            if area.kind == "household" and (district := index.district(area.district or "")):
                served.add(district)
        elif area.kind == "household":
            found = household_clauses(index, area, variants)
            if area.district and (district := index.district(area.district)):
                served.add(district)
        else:
            found, wholes, left_out = listed_clauses(index, area)
            whole_rules[area.kind] += [(d, ex, area.id) for d, ex in wholes]
            unmatched += [f"{area.kind}: {place}" for place in left_out]
        if provider:
            found = [(s, c) for s, c in found if s.district in provider.elderships]
        if not found and not wholes and not skipped:
            unmatched.append(f"{area.kind}: {area.name[:80]}")
        for settlement, clause in found:
            per_settlement[settlement.code][area.kind].append(clause)
    if provider:
        served &= provider.elderships

    locations = []
    stats: dict[str, int] = defaultdict(int)
    for settlement in registry.settlements:
        if settlement.district not in served:
            continue
        clauses = per_settlement[settlement.code]
        for kind, rules in whole_rules.items():
            for district, excluded, area_id in rules:
                if district == settlement.district and settlement.code not in excluded:
                    clauses[kind].append(Clause(area_id, None, fallback=True))
        for kind in clauses:
            clauses[kind] = newest_list(clauses[kind], by_id)

        simplify = place_lists or bool(municipal)
        schedule = {kind: r for kind in kinds if (r := resolve(clauses.get(kind, []), simplify))}
        town = settlement.code in towns_by_street
        # MixedRoutes: neither its towns nor its villages, but for the kinds its provider's
        # routes list by street (Provider.listed_kinds); the app offers the rows of the other
        # kinds for a street no route names.
        listed = (
            set(schedule)
            if (routes and not mixed) or town
            else set(provider.listed_kinds)
            if mixed and provider
            else set()
        )
        if listed:
            # A route names every street it serves, so a street no route names has no pickup
            # (apartment buildings with shared containers, gardens without food waste). An
            # empty list says so; without it the app would offer every row of the town. Not
            # for SettlementRows: its lists of streets leave out new streets, whose houses
            # are served, so the app offers the settlement's rows. SectionRoutes' town: its
            # routes name the streets of private houses, but not each one for every kind (Bočių
            # g. of Jurbarkas has green waste, no mixed waste route): only a street no route of
            # any kind names has none.
            every = [street_key(t) for t in settlement.streets] + sorted(variants[settlement.code])
            if town:
                named = {key for r in schedule.values() for key in r.get("streets", {})}
                every = [key for key in every if key not in named]
            for kind, r in schedule.items():
                if kind in listed and set(r) == {"streets"}:
                    r["streets"] = dict(
                        sorted({**dict.fromkeys(every, []), **r["streets"]}.items())
                    )
        street_keys = {k for r in schedule.values() for k in r.get("streets", {})}
        location: dict = {
            "id": f"g{settlement.code}",
            "name": settlement.name,
            "type": settlement.abbr,
            "district": settlement.district,
        }
        if provider and not provider.legacy:
            location["provider"] = provider.id
        if provider and (municipality := provider.municipality_of(settlement.district)):
            location["municipality"] = municipality
        if street_keys:
            # The user needs to pick a street only where some schedule splits by street.
            location["streets"] = [[street_key(t), t.label] for t in settlement.streets] + [
                [key, label] for key, label in sorted(variants[settlement.code].items())
            ]
        if schedule:
            location["schedule"] = schedule
        locations.append(location)

        for kind in kinds:
            r = schedule.get(kind)
            state = (
                "none"
                if not r
                else "single"
                if "area" in r and not r.get("streets")
                else ("byStreet" if r.get("streets") else "ambiguous")
            )
            stats[f"{kind}.{state}"] += 1

    stats["locations"] = len(locations)
    stats["unmatchedRows"] = len(unmatched)
    report = {"stats": dict(sorted(stats.items())), "unmatched": unmatched}
    if reader or municipal:
        report["unknownPlaces"] = unknown_parts
    return locations, report
