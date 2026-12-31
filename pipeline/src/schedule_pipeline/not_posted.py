"""Evidence that a provider hasn't posted its next period yet.

ScheduleDataRunsOut (docs/monitoring.md) fires when a schedule's dates end soon. That is one of
two things: the next period is posted and isn't read, which someone must fix, or it isn't
posted, and there is nothing to do but wait. A build can tell them apart on the day it reads the
provider's page itself: `sweep` goes through everything in the page's content that a schedule
could be (a link, a document, an image, a frame, a text that names a later year) and says what of
it wasn't read.

- Something that names a year after the last one read may be the next period: no evidence, and a
  build warning.
- Something else that wasn't read (a link without a year, a new image) is a build warning.
  status.py publishes no evidence for a source with a warning nobody has checked
  (pipeline/known-warnings.json), so a new file of any name withholds it, and the
  new-warnings alert says so the same day.
- With nothing of the kind, the files the module read are marked (SourceFile.swept), the build
  publishes their waste types (`notPosted`, build.build_dataset), and the alert waits. Once the
  year has begun the modules warn that its schedule isn't on the page. That is what the evidence
  says, so next to it these warnings aren't new ones (`waiting`).

Only for a page read from the site in the same run: a site copy (snapshot.py) has the page of
the day its files last changed, and a part kept from an earlier build says nothing of today.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from pathlib import PurePosixPath
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

from .model import Kind, ParseResult, SourceFile, clean_text
from .registry import fold

# What a schedule is published as, by the end of a link's address.
DOCUMENTS = frozenset(
    ".pdf .xls .xlsx .xlsm .ods .csv .doc .docx .odt .rtf .ppt .pptx .zip .rar .7z .jpg .jpeg .png"
    " .gif .webp .tif .tiff .svg".split()
)
# Elements without an end tag.
_VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
# Elements inside a line: the text goes on without a space ("20<b>27</b> m.").
_INLINE = frozenset(
    "a abbr b bdi big cite code em font i ins mark q s small span strong sub sup u var wbr".split()
)
_TABLE = frozenset("table caption thead tbody tfoot tr th td".split())
_MEDIA = {"img": "src", "iframe": "src", "embed": "src", "object": "data", "video": "src"}
# Where the address is until a page's script loads the picture.
_LAZY = ("data-src", "data-lazy-src", "data-original")
# Links that lead nowhere by themselves: their text is the page's.
_NO_ADDRESS = ("#", "mailto:", "tel:", "javascript:")
# Attributes that don't lead to a document: what links and media have (read as such), and names.
_NOT_SEARCHED = frozenset(
    "href src srcset data-srcset class id alt title download aria-label name".split()
)
_DOCUMENT_IN = re.compile(
    r"[^\s\"'()<>,;=]+(?:" + "|".join(re.escape(x) for x in sorted(DOCUMENTS)) + r")(?![\w.])", re.I
)
_YEAR = re.compile(r"(?<!\d)20\d{2}(?!\d)")


# What the modules say once a year has begun whose schedule isn't on the page.
_WAITING = re.compile(
    r"no (?:[\w ]+ schedule for \d{4} on the page|page of \d{4})"
    r"|\d{4} m\.: its page lists no schedules of the households that sort their waste yet; the page"
    r" of \d{4} isn't read yet"
)


@dataclass(frozen=True)
class Content:
    """Where a page has its own content, next to menus, news and footers: the element `tag`, with
    the class `css` if given."""

    tag: str
    css: str = ""

    def is_(self, tag: str, attrs: dict[str, str | None]) -> bool:
        return tag == self.tag and (not self.css or self.css in (attrs.get("class") or "").split())


@dataclass
class Found:
    """What a sweep found that wasn't read: build warnings, and whether any of it names a later
    year (or the content itself wasn't found), so nothing can be said about the next period."""

    warnings: list[str] = field(default_factory=list)
    later: bool = False


class _Page(HTMLParser):
    """The links with their texts, the media, the documents other attributes name, and the text
    outside links and all of it, inside the content."""

    def __init__(self, content: Content) -> None:
        super().__init__()
        self.content = content
        self.found = False
        self.open: list[str] = []  # the elements open since the content's, itself first
        self.links: list[tuple[str, list[str]]] = []
        self.media: list[tuple[str, str, str]] = []
        self.named: list[str] = []
        self.text: list[str] = []
        self.all: list[str] = []
        self.link: list[str] | None = None

    def _say(self, text: str) -> None:
        self.all.append(text)
        (self.text if self.link is None else self.link).append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        by_name = {name: value or "" for name, value in attrs}
        if not self.open and not self.content.is_(tag, by_name):
            return
        self.found = True
        if tag not in _VOID:
            self.open.append(tag)
        if tag not in _INLINE:
            self._say(" ")
        if tag in ("a", "area"):
            address = by_name.get("href", "").strip()
            self.link = None
            if address and not address.startswith(_NO_ADDRESS):
                self.text.append(" ")
                self.links.append((address, [by_name.get("alt", "")]))
                if tag == "a":
                    self.link = self.links[-1][1]
        elif tag in _MEDIA:
            addresses = [by_name.get(name, "") for name in (_MEDIA[tag], *_LAZY)]
            address = next((a for a in addresses if a and not a.startswith("data:")), "")
            said = by_name.get("alt") or by_name.get("title") or ""
            self.media.append((tag, address, said))
            if self.link is not None:
                self.link.append(said)
        if tag not in ("img", "source"):
            for name, value in by_name.items():
                if name not in _NOT_SEARCHED:
                    self.named += _DOCUMENT_IN.findall(value.replace("\\/", "/"))

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self.link = None
        if self.open and tag not in _INLINE:
            self._say(" ")
        for i in range(len(self.open) - 1, -1, -1):
            if self.open[i] == tag:
                # An element left open ends with the one around it.
                del self.open[i:]
                return
            # As browsers do: an end tag inside a table, or in a cell, ends nothing around it.
            if self.open[i] == "table" or (self.open[i] in _TABLE and tag not in _TABLE):
                return

    def handle_data(self, data: str) -> None:
        if self.open and "script" not in self.open and "style" not in self.open:
            self._say(data)

    def texts(self, page_url: str) -> dict[str, list[str]]:
        """The links' texts by address: one may be split over several links ("2027" and "m.")."""
        found: dict[str, list[str]] = {}
        for href, words in self.links:
            found.setdefault(urljoin(page_url, href), []).append(clean_text("".join(words)))
        return found


def years(text: str) -> set[int]:
    return {int(year) for year in _YEAR.findall(text)}


def names_later(text: str, latest: int) -> bool:
    return any(year > latest for year in years(text))


def _name(url: str) -> str:
    path = unquote(urlsplit(url).path).rstrip("/")
    return PurePosixPath(path).name


def _same(url: str) -> str:
    """An address without what doesn't change the document: the fragment, http or https."""
    parts = urlsplit(urldefrag(url)[0])
    return f"{parts.netloc.lower().removeprefix('www.')}{unquote(parts.path)}?{parts.query}"


def _read(html: str, content: Content) -> _Page:
    page = _Page(content)
    page.feed(html)
    page.close()
    return page


def sweep(html: str, page_url: str, read: Iterable[str], content: Content, latest: int) -> Found:
    """What the page's content has that a schedule could be and that isn't one of the `read`
    addresses: every link, document, image and frame, whatever it is called, and every text that
    names a year after `latest`, the last one read."""
    page = _read(html, content)
    if not page.found:
        where = f"<{content.tag}>" + (f" of class {content.css}" if content.css else "")
        return Found([f"{page_url}: no {where} on the page: what else it has isn't known"], True)
    known = {_same(urljoin(page_url, url)) for url in read}
    result = Found()

    def report(what: str, said: str, url: str = "") -> None:
        name = _name(url)
        later = names_later(f"{said} {name}", latest)
        result.later = result.later or later
        text = f"on the page and not read: {what} {said[:120]!r}" + (f" ({name})" if name else "")
        if later:
            text += "; it names a later year"
        if text not in result.warnings:
            result.warnings.append(text)

    for url, parts in page.texts(page_url).items():
        said = clean_text(" ".join(parts))
        if _same(url) in known:
            if names_later(said, latest):
                report("another text of a schedule that is read:", said, url)
        elif _same(url) != _same(page_url):
            document = PurePosixPath(_name(url).lower()).suffix in DOCUMENTS
            report("a document" if document else "a link", said, url)
        elif names_later(said, latest):  # a place on the page itself
            report("a link", said, url)
    for tag, address, said in page.media:
        if address and _same(urljoin(page_url, address)) in known:
            continue
        if address or names_later(said, latest):
            report("an image" if tag == "img" else "a frame", clean_text(said), address)
    for address in page.named:
        if _same(urljoin(page_url, address)) not in known:
            report("a document", "", address)
    # The text next to the links, around each later year.
    text = clean_text("".join(page.text))
    for match in _YEAR.finditer(text):
        if int(match[0]) > latest:
            before = text[: match.start()].split()[-4:]
            report("a text", " ".join([*before, *text[match.start() :].split()[:6]]))
    return result


# "2021–2027 m.": a plan's years, not a schedule's.
_YEARS = re.compile(r"20\d{2}\s*[-–—]\s*20\d{2}")


def schedule_links(
    html: str, page_url: str, read: Iterable[str], content: Content, latest: int
) -> Found:
    """As sweep, for a page that lists schedules among much else: only the links that say
    schedule ("grafik") or whose text names a year after `latest`, and the texts that do both. A
    page without a link to those that are read is another one than the list, and shows nothing."""
    page = _read(html, content)
    known = {_same(urljoin(page_url, url)) for url in read}
    texts = page.texts(page_url)
    if not any(_same(url) in known and "grafik" in fold(" ".join(texts[url])) for url in texts):
        return Found(later=True)
    result = Found()

    def report(said: str, url: str = "") -> None:
        # Schedules of the last year read, in another place than those: some may be of the next.
        result.later = result.later or max(years(said), default=0) >= latest
        text = f"on {page_url} and not read: {said[:120]!r}" + (f" ({_name(url)})" if url else "")
        if text not in result.warnings:
            result.warnings.append(text)

    for url, parts in texts.items():
        if _same(url) in known:
            for said in parts:
                if names_later(said, latest):
                    report(said, url)
            continue
        said = clean_text(" ".join(parts))
        if "grafik" in fold(said) or names_later(said, latest):
            report(said, url)
    words = _YEARS.sub(" ", clean_text("".join(page.all))).split()
    for i, word in enumerate(words):
        around = " ".join(words[max(0, i - 5) : i + 6])
        if names_later(word, latest) and "grafik" in fold(around):
            if not any(around in said or said in around for _, said in _parts(texts)):
                report(around)
    return result


def _parts(texts: dict[str, list[str]]) -> list[tuple[str, str]]:
    return [(url, said) for url, parts in texts.items() for said in parts if years(said)]


def mark[T: SourceFile](files: Iterable[tuple[T, bytes]], found: Found) -> list[tuple[T, bytes]]:
    """The files, marked if nothing on their page may be a later period (SourceFile.swept)."""
    return [
        (file if found.later else replace(file, swept=True), content) for file, content in files
    ]


def waiting(text: str) -> bool:
    """Whether a build warning only says that this year's schedule isn't on the page. Next to the
    evidence it says nothing new (status.count_new), and ScheduleDataRunsOut has the time limit."""
    return bool(_WAITING.fullmatch(text))


def kinds(parsed: Iterable[tuple[SourceFile, ParseResult]]) -> list[Kind]:
    """The waste types whose next period isn't posted: every file that has rows of the type is
    marked."""
    of: dict[bool, set[Kind]] = {True: set(), False: set()}
    for file, result in parsed:
        of[file.swept] |= {area.kind for area in result.areas}
    return sorted(of[True] - of[False])
