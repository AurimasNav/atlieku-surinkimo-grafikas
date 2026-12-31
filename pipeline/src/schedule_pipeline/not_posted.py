"""Evidence that a provider hasn't posted its next period yet.

ScheduleDataRunsOut (docs/monitoring.md) fires when a schedule's dates end soon. That is one of
two things: the next period is posted and isn't read, which someone must fix, or it isn't
posted, and there is nothing to do but wait. A build can tell them apart on the day it reads the
provider's page itself: `sweep` goes through everything in the page's content that a schedule
could be (a link to a document, an image, a frame, a link or a text that names a later year)
and says what of it wasn't read.

- Something that names a year after the last one read may be the next period: no evidence, and a
  build warning.
- Something else that wasn't read (a document without a year, a new image) is a build warning.
  status.py publishes no evidence for a source with a warning nobody has checked
  (pipeline/known-warnings.json), so a new file of any name withholds it, and the
  new-warnings alert says so the same day.
- With nothing of the kind, the files the module read are marked (SourceFile.swept), the build
  publishes their waste types (`notPosted`, build.build_dataset), and the alert waits.

Only for a page read from the site in the same run: a site copy (snapshot.py) has the page of
the day its files last changed, and a part kept from an earlier build says nothing of today.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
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
_MEDIA = {"img": "src", "iframe": "src", "embed": "src", "object": "data", "video": "src"}
_YEAR = re.compile(r"(?<!\d)20\d{2}(?!\d)")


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
    """The links with their texts, the media and the other text inside the content."""

    def __init__(self, content: Content) -> None:
        super().__init__()
        self.content = content
        self.found = False
        self.open: list[str] = []  # the elements open since the content's, itself first
        self.links: list[tuple[str, list[str]]] = []
        self.media: list[tuple[str, str, str]] = []
        self.text: list[str] = []
        self.link: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        by_name = dict(attrs)
        if not self.open and not self.content.is_(tag, by_name):
            return
        self.found = True
        if tag not in _VOID:
            self.open.append(tag)
        if tag == "a":
            self.link = []
            self.links.append((by_name.get("href") or "", self.link))
        elif tag in _MEDIA:
            address = by_name.get(_MEDIA[tag]) or by_name.get("data-src") or ""
            said = by_name.get("alt") or by_name.get("title") or ""
            self.media.append((tag, address, said))
            if self.link is not None:
                self.link.append(said)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self.link = None
        if tag in self.open:
            # An element left open ends with the one around it.
            while self.open.pop() != tag:
                pass

    def handle_data(self, data: str) -> None:
        if not self.open or "script" in self.open or "style" in self.open:
            return
        (self.text if self.link is None else self.link).append(data)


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
    addresses. `latest`: the last year read. A link to a page counts if its text or address says
    schedule ("grafik") or names a later year; a document, an image or a frame always does."""
    page = _read(html, content)
    if not page.found:
        where = f"<{content.tag}>" + (f" of class {content.css}" if content.css else "")
        return Found([f"{page_url}: no {where} on the page: what else it has isn't known"], True)
    known = {_same(urljoin(page_url, url)) for url in read}
    result = Found()
    seen: set[str] = set()

    def report(what: str, said: str, url: str = "") -> None:
        name = _name(url)
        later = names_later(f"{said} {name}", latest)
        result.later = result.later or later
        text = f"on the page and not read: {what} {said[:120]!r}" + (f" ({name})" if name else "")
        if later:
            text += "; it names a later year"
        if text not in seen:
            seen.add(text)
            result.warnings.append(text)

    # Several links to one address are one: a text may be split over them ("2027" and "m.").
    texts: dict[str, list[str]] = {}
    for href, words in page.links:
        if href and not href.startswith(("mailto:", "tel:", "javascript:")):
            texts.setdefault(urljoin(page_url, href), []).append("".join(words))
    for url, parts in texts.items():
        said = clean_text(" ".join(parts))
        same = _same(url)
        if same in known:
            if names_later(said, latest):
                report("another text of a schedule that is read:", said, url)
            continue
        if same == _same(page_url) and not names_later(said, latest):
            continue  # a place on the page itself
        name = _name(url)
        if PurePosixPath(name.lower()).suffix in DOCUMENTS:
            report("a document", said, url)
        elif "grafik" in fold(f"{said} {name}") or names_later(f"{said} {name}", latest):
            report("a link", said, url)
    for tag, address, said in page.media:
        if address.startswith("data:") or _same(urljoin(page_url, address)) in known:
            continue
        report("an image" if tag == "img" else "a frame", clean_text(said), address)
    # The text next to the links, around each later year.
    text = clean_text(" ".join(page.text))
    for match in _YEAR.finditer(text):
        if int(match[0]) > latest:
            before = text[: match.start()].split()[-4:]
            report("a text", " ".join([*before, *text[match.start() :].split()[:6]]))
    return result


def schedule_links(
    html: str, page_url: str, read: Iterable[str], content: Content, latest: int
) -> Found:
    """As sweep, for a page that lists schedules among much else: only the links that say
    schedule ("grafik") and name a year, or a page of `read` for another one."""
    page = _read(html, content)
    known = {_same(urljoin(page_url, url)) for url in read}
    links = [(urljoin(page_url, href), clean_text("".join(words))) for href, words in page.links]
    links = [(url, said) for url, said in links if "grafik" in fold(said) and years(said)]
    if not any(_same(url) in known for url, _ in links):
        return Found(later=True)  # another page than the list: it says nothing
    result = Found()
    for url, said in links:
        later = names_later(said, latest)
        if later or (_same(url) not in known and max(years(said)) == latest):
            result.later = True
            result.warnings.append(f"on {page_url} and not read: {said[:120]!r} ({_name(url)})")
    return result


def mark[T: SourceFile](files: Collection[tuple[T, bytes]], found: Found) -> list[tuple[T, bytes]]:
    """The files, marked if nothing on their page may be a later period (SourceFile.swept)."""
    return [
        (file if found.later else replace(file, swept=True), content) for file, content in files
    ]


def kinds(parsed: Iterable[tuple[SourceFile, ParseResult]]) -> list[Kind]:
    """The waste types whose next period isn't posted: every file that has rows of the type is
    marked."""
    of: dict[bool, set[Kind]] = {True: set(), False: set()}
    for file, result in parsed:
        of[file.swept] |= {area.kind for area in result.areas}
    return sorted(of[True] - of[False])
