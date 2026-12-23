r"""Typed links between indexed things, read from what they already say (issue #241).

A document names others: a Markdown link, a ``[[wiki link]]``, a GitHub issue, the
decision it supersedes, a skill it relies on. This module reads those links, with no
model, so that whoever found one thing can ask what is around it::

    from ir.links import ego

    ego("reports:my_repo/docs/adr/0012-storage.md")

Three steps, each usable alone:

- a :data:`LinkExtractor` turns one :class:`LinkDocument` into :class:`Link` records that
  keep the file and the line they were read from;
- :func:`link_graph` runs the extractors over the built corpora and matches what they name
  with what is indexed. A target nothing answers to stays in the graph, marked
  ``dangling``, and so does a name several things answer to, marked ``ambiguous``: a
  broken link is worth seeing;
- :func:`ego` cuts out one node with its neighbours, as a nodes-and-links document any
  graph renderer or agent can read.

Nothing here changes what a search returns. The graph is derived: it is kept in the cache
folder until a build changes one of its corpora, so it can be older than the files
(``refresh=True`` reads them again).

Link types are documented, not enforced. This module writes ``mentions``, ``supersedes``,
``amends``, ``depends_on``, ``part_of`` and, between GitHub issues, ``blocked_by``; an
extractor of your own can add others, for which these names map to existing vocabularies
(PROV-O, Dublin Core, OSLC, GitHub): ``closes``, ``implements``, ``verifies``, ``duplicate_of``,
``derived_from``, ``generated_by``, ``attributed_to``, ``replies_to``, ``answers``,
``discusses``, ``uses``. A link is stored once, at the end made later: "superseded by X"
is read as X ``supersedes`` this.

``how`` says how much to trust a link: ``recorded`` (written as a link or a field),
``observed`` (named in the text), ``inferred`` (completed by a guess, such as the
repository of a bare ``#12``).
"""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import json
import os
import re
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import numpy as np

from .base import Record
from .config import cache_dir, excluded_patterns
from .find import LOCAL_PATH_KEYS, git_origin, live_redactor, open_built_corpus
from .graph import normalize_dist_name
from .scopes import split_names
from .secret_scan import redact_location, redact_secrets

MENTIONS = "mentions"
SUPERSEDES = "supersedes"
AMENDS = "amends"
DEPENDS_ON = "depends_on"
PART_OF = "part_of"
BLOCKED_BY = "blocked_by"

#: Values of :attr:`Link.how`, most to least certain.
HOW = ("recorded", "observed", "inferred")

#: Bumped when the extractors or the cached layout change.
_GRAPH_VERSION = 6
#: Seconds after which a temporary file is nobody's.
_TEMPORARY_FOR = 3600

#: Graphs kept in the cache folder beside the default one, for calls with ``corpora=``.
_MAX_KEPT = 4

#: A file larger than this many bytes is not read; its indexed text is.
_MAX_FILE_SIZE = 5_000_000

#: The most lines read as the list under a "Supersedes:", and the longest line in which
#: such a word is looked for.
_MAX_LIST = 50
_MAX_LINE = 10_000

#: Neighbours an :func:`ego` document holds unless told otherwise.
DFLT_LIMIT = 50


@dataclass(frozen=True)
class Link:
    """One typed link. ``dst`` is a node id, or what the text names (see :data:`_NAMED`)."""

    src: str
    dst: str
    type: str = MENTIONS
    source_file: str | None = None
    source_line: int | None = None
    how: str = "recorded"
    #: What the text calls the target, if anything.
    label: str = ""


@dataclass(frozen=True)
class LinkDocument:
    """What an extractor reads: one artifact's text, and where it comes from."""

    id: str
    text: str
    #: The file ``text`` was read from; ``None`` when it comes from the index.
    path: str | None = None
    #: Where its relative links start from when ``text`` comes from the index and nothing
    #: may be looked up on the disk: what they name is then told by the path alone.
    place: str | None = None
    #: ``owner/name`` of the GitHub repository the file is in, which a bare ``#12`` needs.
    repo: str | None = None
    fields: Mapping[str, Any] = field(default_factory=dict)

    def link(self, dst: str, *, line: int | None = None, **kw: Any) -> Link:
        """A :class:`Link` from this document, with its provenance."""
        line = line if self.path else None
        return Link(self.id, dst, source_file=self.path, source_line=line, **kw)

    @cached_property
    def prose(self) -> list[tuple[int, str]]:
        """``(line number, line)`` outside fenced code, whose links are examples."""
        lines, fence = [], ""
        for n, line in enumerate(self.text.replace("\r\n", "\n").split("\n"), 1):
            mark = _FENCE.match(line)
            if fence:
                if mark and mark.group(1).startswith(fence) and not mark.group(2):
                    fence = ""
            elif mark:
                fence = mark.group(1)
            else:
                lines.append((n, line))
        return lines


#: ``(document) -> links``. A target is written as a node id or in a :data:`_NAMED` form.
LinkExtractor = Callable[[LinkDocument], Iterable[Link]]

_FENCE = re.compile(
    r"[ \t>]{0,12}(?:[-*+][ \t]{1,4})?(`{3,}(?=[^`]*$)|~{3,})[ \t]*(\S*)"
)
_CODE = re.compile(r"(?<!`)(`+)(?!`).{1,400}?(?<!`)\1(?!`)")
#: ``[label](target "title")``. The label may hold brackets (a badge), the target balanced
#: parentheses. After a letter, a digit or ``]`` it is code: ``rows[0](x)``.
_MD_LINK = re.compile(
    r"(?<![!A-Za-z0-9\]])\[((?:[^\[\]]|\[[^\[\]]{0,200}\]){0,300})\]"
    r"\([ \t]{0,9}(<[^<>\n]{1,1000}>|(?:[^()\s<>]|\([^()\s<>]{0,200}\)){1,1000})"
    r"[ \t]{0,9}(?:\"[^\"\n]{0,300}\"|'[^'\n]{0,300}'|\([^()\n]{0,300}\))?[ \t]{0,9}\)"
)
_IMAGE = re.compile(r"!\[([^\[\]]{0,200})\](?:\([^()]{0,1000}\))?")
_MD_REFERENCE = re.compile(
    r"^[ ]{0,3}\[(?!\^)([^\[\]]{1,300})\]:[ \t]{1,9}<?([^\s<>]{1,1000})"
)
_WIKI = re.compile(
    r"\[\[(?![\s\"'])([^\[\]|#\n]{1,200}?)(?<!\s)(?:#[^\[\]|\n]{0,200})?"
    r"(?:\|([^\[\]\n]{0,200}))?\]\]"
)
_GH_URL = re.compile(
    r"https?://github\.com/([\w-]{1,100}/[\w.-]{1,100})/(?:issues|pull|discussions)/(\d{1,9})"
)
_GH_SHORT = re.compile(
    r"(?<![\w/.#-])([A-Za-z0-9][\w-]{0,99}/[\w.-]{1,100})#([1-9]\d{0,5})\b"
)
#: Five digits at most: more is a colour (``#333333``).
_GH_BARE = re.compile(r"(?<![\w/&#{.-])#([1-9]\d{0,4})\b(?![-.]\w)")
_ADR = re.compile(r"(?i)\bADR[-_ ]{0,2}(\d{1,5})\b")
_RELATION = re.compile(
    r"(?i)\b(supersede[sd]|amend(?:s|ed))(?![A-Za-z0-9])([ _-]by\b)?"
)
#: Where what a relation names ends: the sentence, the table cell, or the next relation.
_STATEMENT_END = re.compile(
    r"\.[*_)\"']{0,4}(?=\s|$)|\||·|(?i:\bbut not\b|\b(?:supersede[sd]|amend(?:s|ed))(?![A-Za-z0-9]))"
)
_SENTENCE_END = re.compile(r"\.[*_)\"']{0,4}(?=\s)|·")
_NOTHING = re.compile(r"(?i)\W{0,10}(?:none|nothing|n/a)\b")
_THIS = re.compile(r"(?i)(?<![A-Za-z0-9])this(?![A-Za-z0-9])")
_CLAUSE_END = re.compile(r"[,;]|\band\b")
#: What may stand before a relation that this document itself has: "Status: accepted, now".
_OWN_WORDS = re.compile(
    r"(?i)(?:\W|_|\d{4}-\d\d-\d\d|(?:this|it|status|state|adr|rfc|decision|document|doc"
    r"|issue|page|note|plan|spec|design|proposal|report|record|version|is|was|has|been"
    r"|and|also|now|partly|partially|fully|later|accepted|proposed|deprecated|rejected"
    r"|draft|closed|done)(?![A-Za-z0-9])){0,40}"
)
_LIST_ITEM = re.compile(r"([ \t]{0,12})(?:[-*+]|\d{1,3}[.)])[ \t]")
_FIELD_ITEM = re.compile(
    r"[ \t]{0,12}[-*+][ \t]{1,4}[*_]{0,3}[A-Za-z][A-Za-z ]{0,30}[*_]{0,3}:"
)
_SKILL = re.compile(
    r"`/?([a-z0-9][\w:-]{1,80})`[ ]{1,2}skill\b|\bskill[ ]{1,2}`/?([a-z0-9][\w:-]{1,80})`"
    r"|\bskills/([a-z0-9][\w-]{1,80})/SKILL\.md"
)

#: The forms of a target the text names, before it is matched with what is indexed. One
#: that nothing indexed answers to keeps this id. The value: whether it is then
#: ``dangling`` (something is missing) or just outside the corpora.
_NAMED = {
    "file": True,  # file:<absolute path>; not dangling when the file exists
    "wiki": True,  # wiki:<name>
    "skill": True,  # skill:<name>
    "adr": True,  # adr:<folder>#<number>
    "package": False,  # package:<name>
    "github": False,  # github:<owner>/<repo>#<number>
}


# --------------------------------------------------------------------------- #
# Extractors
# --------------------------------------------------------------------------- #


def _without_code(line: str) -> str:
    """``line`` with its inline code blanked: what is quoted there is a form, not a link."""
    return _CODE.sub(lambda m: " " * len(m.group()), line) if "`" in line else line


def _file_target(target: str, doc: LinkDocument) -> str | None:
    """``file:<absolute path>`` for the target of a Markdown link, if it is a file."""
    target = target.strip("<>")
    from_path = doc.path or doc.place
    if from_path is None or target.startswith("#"):
        return None
    if target.startswith("/") and doc.path and not os.path.exists(unquote(target)):
        return None  # a path of the web site the text came from
    if target.startswith("file://"):
        target = urlsplit(target).path
    elif re.match(r"[A-Za-z][A-Za-z0-9+.-]+:", target):  # another scheme
        return None
    target = unquote(re.split(r"[?#]", target, maxsplit=1)[0])
    if not target or "\0" in target:
        return None

    def seen_from(path: str) -> str:
        return os.path.normpath(os.path.join(os.path.dirname(path), target))

    path = seen_from(from_path)
    if doc.path and not os.path.exists(
        path
    ):  # a document reached through a symbolic link
        real = seen_from(real_path(doc.path))
        path = real if os.path.exists(real) else path
    return f"file:{Path(path).as_posix()}"


def markdown_links(doc: LinkDocument) -> Iterator[Link]:
    """``[text](other.md)`` and ``[text]: other.md``, for targets that are local files.

    >>> d = LinkDocument("r:a", "see [the plan](../plan.md#why)", path="/d/x/a.md")
    >>> [(link.dst, link.source_line, link.label) for link in markdown_links(d)]
    [('file:/d/plan.md', 1, 'the plan')]
    """
    for n, line in doc.prose:
        if "](" in line or "]:" in line:
            line = _without_code(line)
            for pattern in (_MD_LINK, _MD_REFERENCE):
                for label, target in pattern.findall(line):
                    if dst := _file_target(target, doc):
                        label = _IMAGE.sub(r"\1", label).strip()
                        yield doc.link(dst, line=n, label=label)


def wiki_links(doc: LinkDocument) -> Iterator[Link]:
    """``[[name]]``, ``[[name|text]]`` and ``[[name#section]]``.

    >>> d = LinkDocument("r:a", "as in [[storage-choice|that note]], not `[[form]]`")
    >>> [(link.dst, link.label) for link in wiki_links(d)]
    [('wiki:storage-choice', 'that note')]
    """
    for n, line in doc.prose:
        if "[[" in line:
            for name, label in _WIKI.findall(_without_code(line)):
                yield doc.link(f"wiki:{name}", line=n, label=label.strip())


def github_links(doc: LinkDocument) -> Iterator[Link]:
    """Issues, pull requests and discussions: their URL, ``owner/repo#12``, or ``#12``.

    A bare ``#12`` is read in the document's own repository, and left out when that is
    not known: nothing then says which issue it is.

    >>> d = LinkDocument("r:a", "after acme/tool#7 and #12", repo="acme/app")
    >>> [(link.dst, link.how) for link in github_links(d)]
    [('github:acme/tool#7', 'recorded'), ('github:acme/app#12', 'inferred')]
    """
    for n, line in doc.prose:
        if "#" not in line and "github.com/" not in line:
            continue
        line = _without_code(line)
        labels = {url: text for text, url in _MD_LINK.findall(line)}
        for m in _GH_URL.finditer(line):
            label = labels.get(m.group(), "").strip()
            yield doc.link(_github_id(*m.groups()), line=n, label=label)
        line = _GH_URL.sub(" ", line)
        # a link's target is not text: ``setup.md#2-install`` is no issue 2
        line = _MD_REFERENCE.sub(" ", _MD_LINK.sub(r" \1 ", line))
        for m in _GH_SHORT.finditer(line):
            yield doc.link(_github_id(*m.groups()), line=n)
        if doc.repo:
            for m in _GH_BARE.finditer(line):
                yield doc.link(_github_id(doc.repo, m.group(1)), line=n, how="inferred")


def _github_id(repo: str, number: str) -> str:
    return f"github:{repo.lower()}#{int(number)}"


def decision_links(doc: LinkDocument) -> Iterator[Link]:
    """``Supersedes`` / ``Amends`` lines, in either direction, with whatever they name.

    The targets are on the same line, or in the list under it: a Markdown or wiki link, a
    GitHub issue, or ``ADR 12`` (the decision with that number in the same folder).
    ``recorded`` when the line starts with the word. In running text, ``observed``, and
    only when the sentence is about this document ("this amends ADR 2", "Status: accepted,
    superseded by #4"): one about anything else ("ADR 5 supersedes ADR 2", "none of this
    supersedes it") is left out. A sentence with no subject ("Amends ADR 2.") is read as
    about this document, except inside a table; a question or a condition is not told
    from a statement.

    >>> d = LinkDocument("r:a", "- **Status**: superseded by ADR-0012", path="/d/3-a.md")
    >>> [(link.src, link.type, link.dst) for link in decision_links(d)]
    [('adr:/d#12', 'supersedes', 'r:a')]
    """
    lines = doc.prose
    for i, (n, line) in enumerate(lines):
        if len(line) > _MAX_LINE or not _RELATION.search(line):
            continue
        line = _without_code(line)
        plain = _WIKI.sub(_blank, _MD_LINK.sub(_blank, line))
        in_table = line.lstrip().startswith("|")
        is_own, read_to = True, 0
        for m in _RELATION.finditer(line):
            *earlier, before = _SENTENCE_END.split(line[read_to : m.start()])
            is_own = _is_own(before, doc, goes_on=is_own and read_to and not earlier)
            if in_table and earlier and not _THIS.search(before):
                is_own = False  # about the row, as far as one can tell
            read_to = m.end()
            verb, by = m.group(1).lower(), m.group(2)
            if not is_own or (verb in ("superseded", "amended") and not by):
                continue
            is_field = not re.search(r"\w", line[: m.start()])
            said = line[m.end() :]
            if said.strip(" \t*_:"):
                said = said.lstrip(" \t|*_:") if is_field else said
                if _NOTHING.match(said):
                    continue
                rest = [(n, _statement(line, plain, len(line) - len(said)))]
            else:  # "Supersedes:" and a list under it
                rest = _list_under(lines, i)
            for at, text in rest:
                for link in _targets(text, doc):
                    kind = SUPERSEDES if verb.startswith("supersede") else AMENDS
                    ends = (link.dst, doc.id) if by else (doc.id, link.dst)
                    yield Link(
                        *ends,
                        type=kind,
                        source_file=doc.path,
                        source_line=at if doc.path else None,
                        how="recorded" if is_field else "observed",
                        label="" if by else link.label,
                    )


def _is_own(before: str, doc: LinkDocument, *, goes_on: bool) -> bool:
    """Whether a relation after ``before``, in one sentence, is one ``doc`` itself has.

    ``goes_on``: the sentence has already said one ("supersedes ADR 1, amended by ADR 2").
    """
    here = doc.path or doc.place
    if here and (number := _decision_number(Path(here).stem)) is not None:
        before = re.sub(rf"(?i)\bADR[-_ ]{{0,2}}0{{0,4}}{number}\b", "this", before)
    if _OWN_WORDS.fullmatch(before):
        return True
    clause = _CLAUSE_END.split(before)[-1]
    speaks_of_this = goes_on or _THIS.search(clause)
    return bool(speaks_of_this and clause != before and _OWN_WORDS.fullmatch(clause))


def _blank(found: re.Match) -> str:
    return "x" * len(found.group())


def _statement(line: str, plain: str, start: int) -> str:
    """``line`` from ``start`` to the end of its sentence, cell or parenthesis.

    ``plain`` is ``line`` with its links blanked: what they hold ends nothing.
    """
    end = _STATEMENT_END.search(plain, start)
    stop = end.start() if end else len(plain)
    if end and _RELATION.match(plain, stop):  # what begins that relation is its own
        clauses = list(_CLAUSE_END.finditer(plain, start, stop))
        stop = clauses[-1].start() if clauses else stop
    depth = 0
    for at in range(start, stop):
        depth += (plain[at] == "(") - (plain[at] == ")")
        if depth < 0:
            return line[start:at]
    return line[start:stop]


def _list_under(lines: Sequence[tuple[int, str]], i: int) -> list[tuple[int, str]]:
    """The items of the list under line ``i``: if that is an item too, the deeper ones."""
    field_item = _LIST_ITEM.match(lines[i][1])
    items = []
    for n, line in lines[i + 1 : i + 1 + _MAX_LIST]:
        item = None if _FIELD_ITEM.match(line) else _LIST_ITEM.match(line)
        if item and (not field_item or len(item.group(1)) > len(field_item.group(1))):
            items.append((n, line))
        elif line.strip():
            break
    return items


def _decision_number(stem: str) -> int | None:
    """The number a decision's file name starts with.

    >>> _decision_number("0012-storage"), _decision_number("adr-3"), _decision_number("a4")
    (12, 3, None)
    """
    found = re.match(r"(?i)(?:adr[-_]?)?(\d{1,5})(?!\d)", stem)
    return int(found.group(1)) if found else None


def _targets(text: str, doc: LinkDocument) -> Iterator[Link]:
    """Whatever ``text``, a piece of ``doc``, names."""
    piece = replace(doc, text=text)
    for extract in (markdown_links, wiki_links, github_links):
        yield from extract(piece)
    if here := doc.path or doc.place:
        folder = Path(here).parent.as_posix()
        for m in _ADR.finditer(_MD_LINK.sub(" ", text)):
            yield doc.link(f"adr:{folder}#{int(m.group(1))}")


def skill_mentions(doc: LinkDocument) -> Iterator[Link]:
    """A skill named as one: "the ``x`` skill", "skill ``x``", ``skills/x/SKILL.md``.

    >>> [link.dst for link in skill_mentions(LinkDocument("s:a", "use the `tidy-up` skill"))]
    ['skill:tidy-up']
    """
    for n, line in doc.prose:
        if "skill" in line:
            for names in _SKILL.findall(line):
                yield doc.link(f"skill:{''.join(names)}", line=n, how="observed")


def field_links(doc: LinkDocument) -> Iterator[Link]:
    """What the index records as a field: a package's ``deps``, a skill's ``parent``.

    No line of a file says it, so these links have no ``source_file``.
    """
    deps = doc.fields.get("deps")
    for dep in deps if isinstance(deps, (list, tuple)) else ():
        yield Link(doc.id, f"package:{normalize_dist_name(dep)}", DEPENDS_ON)
    parent = doc.fields.get("parent")
    if isinstance(parent, str) and parent:
        yield Link(doc.id, f"package:{normalize_dist_name(parent)}", PART_OF)


def issue_links(doc: LinkDocument) -> Iterator[Link]:
    """What GitHub records between issues (:mod:`ir.issues`): what blocks one, its parent.

    Each is read from either end, so one issue of the two is enough. No line of a file
    says it, so these links have no ``source_file``.

    >>> d = LinkDocument("i:acme/app#1", "", fields={
    ...     "github_issue": "acme/app#1", "blocked_by": ["acme/tool#7"], "sub_issues": ["acme/app#2"]})
    >>> [(x.src, x.type, x.dst) for x in issue_links(d)]
    [('i:acme/app#1', 'blocked_by', 'github:acme/tool#7'), ('github:acme/app#2', 'part_of', 'i:acme/app#1')]
    """
    if not _issue_name(doc.fields):
        return

    def related(field: str) -> Iterator[str]:
        names = doc.fields.get(field)
        for name in names if isinstance(names, (list, tuple)) else ():
            if found := _GH_SHORT.fullmatch(str(name)):
                yield _github_id(*found.groups())

    for other in related("blocked_by"):
        yield Link(doc.id, other, BLOCKED_BY)
    for other in related("blocks"):
        yield Link(other, doc.id, BLOCKED_BY)
    for other in related("sub_issue_of"):
        yield Link(doc.id, other, PART_OF)
    for other in related("sub_issues"):
        yield Link(other, doc.id, PART_OF)


def _issue_name(fields: Mapping[str, Any]) -> str:
    """``owner/repo#12``, in lower case, when ``fields`` are those of a GitHub issue."""
    found = _GH_SHORT.fullmatch(str(fields.get("github_issue") or ""))
    return _github_id(*found.groups()).partition(":")[2] if found else ""


DFLT_EXTRACTORS: tuple[LinkExtractor, ...] = (
    field_links,
    issue_links,
    decision_links,
    markdown_links,
    wiki_links,
    github_links,
    skill_mentions,
)


# --------------------------------------------------------------------------- #
# The documents of the corpora
# --------------------------------------------------------------------------- #

_TITLE = re.compile(r"#[ \t]{1,9}(\S.{0,300})")
_FM_TITLE = re.compile(r"\A---\s*\n(?:[^\n]*\n){0,40}?title:[ \t]*([^\n]{1,300})\n")
_TEXT_SUFFIXES = (".md", ".markdown", ".mdx", ".rst", ".txt")


def _text_file(path: str | None) -> Path | None:
    """The file to read links from: ``path``, or the README of a folder."""
    if not path:
        return None
    here = Path(path)
    try:
        if here.is_dir():
            here = here / "README.md"
        if here.suffix.lower() not in _TEXT_SUFFIXES or not here.is_file():
            return None
        return here if here.stat().st_size <= _MAX_FILE_SIZE else None
    except (OSError, ValueError):  # no name for a file here, or a folder that is closed
        return None


def exclusion(patterns: Sequence[str]) -> Callable[[str], bool]:
    """``(path) -> whether it is under one of the exclude ``patterns``."""
    from .sources import _is_under_excluded

    if not patterns:
        return lambda path: False

    @lru_cache(maxsize=None)
    def is_excluded(path: str) -> bool:
        try:
            return _is_under_excluded(Path(path), patterns)
        except (OSError, RuntimeError):  # links that go round in a circle
            return True

    return is_excluded


def _repo_of(folder: Path, *, known: dict[Path, str | None]) -> str | None:
    """``owner/name`` of the GitHub repository ``folder`` is in (``known`` is a memo)."""
    if folder not in known:
        known[folder] = None  # also ends the climb at the root
        if (folder / ".git").exists():
            known[folder] = git_origin(folder)
        elif folder.parent != folder:
            known[folder] = _repo_of(folder.parent, known=known)
    return known[folder]


def documents(
    corpora: Mapping[str, Any],
    *,
    exclude: Sequence[str] = (),
    read_files: bool = True,
) -> Iterator[tuple[LinkDocument, dict]]:
    """``(document, node)`` for each artifact of ``corpora`` (``{name: corpus}``).

    The text is the file's, so that a link has a line; the indexed text when there is no
    readable file, or when the corpus was built with a redaction that cannot be repeated
    here. A file's text is as it is on disk; what :func:`make_graph` keeps of it is
    redacted. Artifacts under an ``exclude`` pattern are left out.

    ``read_files=False`` gives the indexed text of them all, and looks nothing up on the
    disk: a file can hold more than was indexed, or be a link to another corpus's.
    """
    is_excluded = exclusion(exclude)
    repos: dict[Path, str | None] = {}
    for corpus_name, corpus in corpora.items():
        may_quote_files = read_files and bool(live_redactor(corpus)("x"))
        artifacts: dict[str, tuple[dict, list[Record]]] = {}
        _ids, metas = corpus.store.metas()
        for meta in metas:
            extra = meta.get("metadata") or {}
            _, records = artifacts.setdefault(meta["artifact_id"], (extra, []))
            records.append(_record_of(meta))
        for artifact_id, (fields, records) in artifacts.items():
            path = next(
                (str(fields[k]) for k in LOCAL_PATH_KEYS if fields.get(k)), None
            )
            if path and is_excluded(path):
                continue
            file, text = _text_file(path) if may_quote_files else None, None
            if file is not None and is_excluded(str(file)):
                file = None  # a README that is a symbolic link to an excluded file
            if file is not None:
                try:
                    text = file.read_text(encoding="utf-8-sig", errors="replace")
                except OSError:
                    file = None
            doc = LinkDocument(
                f"{corpus_name}:{artifact_id}",
                _indexed_text(records) if text is None else text,
                path=str(file) if file else None,
                place=None if read_files else _place_of(path),
                repo=_repo_of(file.parent, known=repos)
                if file
                else _issue_name(fields).partition("#")[0] or None,
                fields=fields,
            )
            yield doc, _node_of(doc, corpus_name, artifact_id, path=path)


def _record_of(meta: Mapping[str, Any]) -> Record:
    """A stored record without its vector."""
    return Record(
        id="",
        artifact_id=meta["artifact_id"],
        surface_kind=meta.get("surface_kind", ""),
        surface_index=meta.get("surface_index") or 0,
        text=meta.get("text", ""),
        vector=np.empty(0, dtype=np.float32),
    )


def _indexed_text(records: Sequence[Record]) -> str:
    """The text of an artifact, from its records: in their order, what two chunks share once.

    In the order they are stored in, a chunk that begins in a block of code would turn the
    rest of the text into code, or code into text.
    """
    from .expand import stitch

    return stitch(sorted(records, key=lambda record: record.surface_index))


def _place_of(path: str | None) -> str | None:
    """The file an item's text is of, by its path alone: a folder's is its README."""
    if path and Path(path).suffix.lower() not in _TEXT_SUFFIXES:
        return os.path.join(path, "README.md")
    return path


def _node_of(doc: LinkDocument, corpus: str, artifact_id: str, *, path) -> dict:
    """The node of an indexed artifact."""
    kind = "document"
    issue = _issue_name(doc.fields)
    if issue:
        kind = "issue"
    elif "skill_path" in doc.fields:
        kind = "skill"
    elif "deps" in doc.fields:
        kind = "package"
    title = str(doc.fields.get("title") or doc.fields.get("name") or "")
    if not title:
        headings = (_TITLE.match(line) for _, line in doc.prose)
        found = _FM_TITLE.search(doc.text) or next(filter(None, headings), None)
        title = found.group(1).rstrip(" \t#").strip("\"' ") if found else ""
    return {
        "id": doc.id,
        "title": redact_secrets(title) or Path(artifact_id).stem,
        "kind": kind,
        "corpus": corpus,
        "path": path,
        "indexed": True,
        "dangling": False,
        "ambiguous": False,
        **({"issue": issue} if issue else {}),
    }


# --------------------------------------------------------------------------- #
# The graph
# --------------------------------------------------------------------------- #


def _slug(name: str) -> str:
    """How two spellings of a name compare: case, and spaces, ``_`` and ``-``, are ignored."""
    return re.sub(r"[\s_-]+", "-", name.strip().lower())


def other_copies(nodes: Mapping[str, dict]) -> set[str]:
    """The nodes of an issue that another corpus holds too, where its links are.

    A note about an issue (a file whose ``github_issue`` names it) is not a copy of it.
    """
    held = _issue_nodes(nodes)
    return {
        id_
        for id_, node in nodes.items()
        if _is_the_issue(id_, node) and held[node["issue"]] != id_
    }


def _is_the_issue(id_: str, node: Mapping[str, Any]) -> bool:
    """Whether a node is its issue, and not a note about it."""
    return id_.partition(":")[2].lower() == node.get("issue")


def _issue_nodes(nodes: Mapping[str, dict]) -> dict[str, str]:
    """``{issue: its node}``: an issue in several corpora has its links at the first by name.

    A note about it has them only when no corpus holds the issue.
    """
    by_name = sorted(nodes, reverse=True)
    return {
        nodes[id_]["issue"]: id_
        for id_ in sorted(by_name, key=lambda i: _is_the_issue(i, nodes[i]))
        if nodes[id_].get("issue")
    }


class _Index:
    """What the indexed nodes can be named by, to match a :data:`_NAMED` target.

    ``follow``: a file is also known by where its symbolic links lead.
    """

    def __init__(self, nodes: Mapping[str, dict], *, follow: bool = True):
        self._follow = follow
        self._by: dict[str, dict[str, list[str]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for id_, node in nodes.items():
            artifact_id = id_.split(":", 1)[1]
            path = node["path"]
            if node.get("issue"):  # known by its number: a ``[[name]]`` is not an issue
                self._by["github"][node["issue"]].append(id_)
                continue
            stem = Path(path or artifact_id).stem
            if node["kind"] == "skill":
                self._by["skill"][_slug(node["title"])].append(id_)
            elif node["kind"] == "package":
                self._by["package"][normalize_dist_name(node["title"])].append(id_)
            for name in (artifact_id, stem, node["title"]):
                same_name = self._by["wiki"][_slug(name.removesuffix(".md"))]
                if id_ not in same_name:
                    same_name.append(id_)
            if path:
                here = Path(path)
                files = {here, Path(real_path(here))} if follow else {here}
                if node["kind"] == "package":
                    files |= {f / "README.md" for f in files}
                for file in files:
                    self._by["file"][file.as_posix()].append(id_)
                if (number := _decision_number(stem)) is not None:
                    self._by["adr"][f"{here.parent.as_posix()}#{number}"].append(id_)
        self._nodes = nodes
        self._file = {
            id_: node.get("issue") or _real_file(node) or id_
            for id_, node in nodes.items()
        }
        self._grouped: dict[tuple, tuple[int, dict]] = {}

    def find(self, target: str, *, near: str) -> tuple[str | None, bool]:
        """The id ``target`` names in a link of the node ``near``, and whether several have it.

        Of several things that answer to a name, the one in the same folder; if that does
        not settle it, none, rather than a guess. One file indexed in two corpora is one
        thing: its node in the corpus of ``near``, else in the first by name that has one
        record of it. When there are only several records of a file, the link is to the file,
        and to none of them in particular; one that ``near`` makes to its own file is to itself.
        """
        form, _, name = target.partition(":")
        if form == "skill":  # ``plugin:skill`` is listed under the skill's own name
            name = _slug(name.rsplit(":", 1)[-1])
        elif form == "wiki":
            name = _slug(name.removesuffix(".md"))
        found = self._by[form].get(name, ())
        if not found and form == "file" and self._follow:
            found = self._by[form].get(Path(real_path(name)).as_posix(), ())
        if len(found) < 2:
            return (found[0] if found else None), False
        n_things, by_folder = self._things(form, name, found)
        if n_things > 1:
            things = by_folder.get(self._folder(near), {})
        else:
            things = {file: ids for t in by_folder.values() for file, ids in t.items()}
        if len(things) != 1:
            return None, True
        ((*same,),) = things.values()
        if near in same:
            return near, False
        by_corpus: dict[str, list[str]] = defaultdict(list)
        for id_ in same:
            by_corpus[self._nodes[id_]["corpus"]].append(id_)
        own = by_corpus.get(self._nodes[near]["corpus"])
        for records in (
            [own] if own else [by_corpus[name] for name in sorted(by_corpus)]
        ):
            if len(records) == 1:
                return records[0], False
        path = self._nodes[same[0]]["path"]
        return (f"file:{Path(path).as_posix()}" if path else None), True

    def _things(self, form: str, name: str, found: Sequence[str]) -> tuple[int, dict]:
        """How many files ``found`` are, and ``{folder: {file: [ids]}}``."""
        if (form, name) not in self._grouped:
            things: dict[str, list[str]] = defaultdict(list)
            for id_ in found:
                things[self._file[id_]].append(id_)
            by_folder: dict[str, dict] = defaultdict(dict)
            for file, ids in things.items():
                by_folder[self._folder(ids[0])][file] = ids
            self._grouped[form, name] = len(things), dict(by_folder)
        return self._grouped[form, name]

    def _folder(self, id_: str) -> str:
        return os.path.dirname(self._nodes[id_]["path"] or "")


def _real_file(node: Mapping[str, Any]) -> str:
    """The real file of a node (a package's is its README), ``""`` without a path."""
    path = node["path"] or ""
    if path and node["kind"] == "package":
        path = os.path.join(path, "README.md")
    return real_path(path) if path else ""


def _outside_node(id_: str, label: str, *, ambiguous: bool) -> dict:
    """The node of a target that no indexed thing, or more than one, answers to."""
    form, _, name = id_.partition(":")
    dangling = _NAMED.get(form, False)
    path = None
    if form == "file":
        path, dangling = name, not os.path.exists(name)
        name = Path(name).name
    elif form == "adr":
        name = f"ADR {name.rpartition('#')[2]}"
    return {
        "id": id_,
        # a label such as "#12" says nothing that "owner/repo#12" does not
        "title": f"{name}: {label}" if label and not name.endswith(label) else name,
        "kind": {"github": "issue", "wiki": "document", "adr": "document"}.get(
            form, form
        ),
        "corpus": None,
        "path": path,
        "indexed": False,
        "dangling": dangling and not ambiguous,
        "ambiguous": ambiguous,
    }


@dataclass(frozen=True)
class LinkGraph:
    """Nodes (``{id: node}``) and the :class:`Link` records between them.

    It has the methods of a :class:`~ir.graph.GraphStore`. ``unread`` maps each corpus
    that could not be opened to the reason.
    """

    nodes: Mapping[str, dict]
    links: Sequence[Link]
    unread: Mapping[str, str] = field(default_factory=dict)

    @cached_property
    def _around(self) -> Mapping[str, list[Link]]:
        around = defaultdict(list)
        for link in self.links:
            around[link.src].append(link)
            around[link.dst].append(link)
        return dict(around)

    def __getitem__(self, node_id: str) -> dict:
        return self.nodes[node_id]

    def neighbors(self, node_id: str, *, edge_type: str | None = None) -> list[str]:
        """The ids ``node_id`` links to, by links of ``edge_type`` if given."""
        out = (link for link in self._around.get(node_id, ()) if link.src == node_id)
        return list(dict.fromkeys(x.dst for x in out if edge_type in (None, x.type)))

    def links_at(self, node_id: str) -> Sequence[Link]:
        """The links with ``node_id`` at either end."""
        return self._around.get(node_id, ())

    def resolve(self, name: str) -> str:
        """The id of the node ``name`` stands for.

        ``name`` is a node id, an artifact id, a file path, an issue (its URL or
        ``owner/repo#12``) or a title. Raises ``LookupError`` when nothing answers to it,
        or when several things do; the message then names them.
        """
        by_issue = _issue_nodes(self.nodes)

        def thing(id_: str) -> str:
            return by_issue.get(self.nodes[id_].get("issue"), id_)

        if name in self.nodes:
            return thing(name)
        issue = _GH_URL.match(name) or _GH_SHORT.fullmatch(name)
        if issue and (id_ := _github_id(*issue.groups())) in self.nodes:
            return id_
        number = id_.partition(":")[2] if issue else None
        path = os.path.abspath(os.path.expanduser(name))
        # the links to a file of several records are at the file, not at one of them
        file = f"file:{Path(path).as_posix()}"
        if file in self.nodes and self.nodes[file]["ambiguous"]:
            return file
        for matches in (
            lambda node: number and node.get("issue") == number,
            lambda node: node["id"].partition(":")[2] == name,
            lambda node: node["path"] in (name, path),
            lambda node: _slug(node["title"]) == _slug(name),
        ):
            found = [id_ for id_, node in self.nodes.items() if matches(node)]
            indexed = [id_ for id_ in found if self.nodes[id_]["indexed"]]
            found = list(dict.fromkeys(map(thing, indexed or found)))
            if len(found) == 1:
                return found[0]
            if found:
                raise LookupError(
                    f"{name!r} names {len(found)} things, give the id of one: "
                    + ", ".join(sorted(found)[:10])
                )
        close = difflib.get_close_matches(name, self.nodes, n=3, cutoff=0.6)
        hint = f"; close: {', '.join(close)}" if close else ""
        raise LookupError(f"nothing indexed or linked to is called {name!r}{hint}")

    def ego(
        self,
        node_id: str,
        *,
        depth: int = 1,
        types: Iterable[str] | None = None,
        limit: int = DFLT_LIMIT,
    ) -> dict:
        """``node_id`` and what is at most ``depth`` links away, in either direction.

        Returns ``{"focus", "nodes", "links", "omitted", "unread"}``: a JSON-ready
        nodes-and-links document. Only links of ``types`` are followed and given (default: all). At most
        ``limit`` neighbours are kept, the nearest first, then typed links before
        ``mentions`` and the more certain before the less; ``omitted`` counts the others
        that were reached.
        """
        focus = self.resolve(node_id)
        types = None if types is None else set(split_names(types))

        def around(id_: str) -> list[Link]:
            links = self._around.get(id_, ())
            return [x for x in links if types is None or x.type in types]

        kept, omitted, frontier = {focus: None}, set(), [focus]
        for _ in range(depth):
            reached = {
                other: None
                for link in sorted(
                    (x for i in frontier for x in around(i)), key=link_rank
                )
                for other in (link.src, link.dst)
                if other not in kept
            }
            frontier = list(reached)[: max(0, limit + 1 - len(kept))]
            kept.update(dict.fromkeys(frontier))
            omitted.update(reached)
        links = dict.fromkeys(
            x for id_ in kept for x in around(id_) if x.src in kept and x.dst in kept
        )
        return {
            "focus": focus,
            "nodes": [dict(self.nodes[id_]) for id_ in kept],
            "links": [link_record(x) for x in sorted(links, key=link_rank)],
            "omitted": len(omitted - set(kept)),
            "unread": dict(self.unread),
        }


def link_rank(link: Link) -> tuple:
    """What orders links, the most telling first: typed before ``mentions``, then the more certain."""
    how = HOW.index(link.how) if link.how in HOW else len(HOW)
    return (link.type == MENTIONS, how)


def notes_on(node: Mapping[str, Any]) -> list[str]:
    """What a reader has to know of a node that is not simply an indexed thing."""
    notes = ["nothing answers to it"] if node["dangling"] else []
    return notes + (["several things answer to it"] if node["ambiguous"] else [])


def describe(around: Mapping[str, Any]) -> str:
    """An :func:`ego` document as text: one line per link, with where it was read."""
    nodes = {n["id"]: n for n in around["nodes"]}
    focus = around["focus"]
    lines = [f"{nodes[focus]['title']}  ({focus})"]
    for link in around["links"]:
        a, b = link["source"], link["target"]
        if focus == a:
            what, other = f"{link['type']} ->", b
        elif focus == b:
            what, other = f"<- {link['type']}", a
        else:  # between two neighbours
            what, other = f"{nodes[a]['title']} {link['type']} ->", b
        node = nodes[other]
        notes = [node["id"], *notes_on(node)]
        notes += [link["how"]] if link["how"] != HOW[0] else []
        lines.append(f"  {what} {node['title']}  ({', '.join(notes)})")
        if link["source_file"]:
            line = f":{link['source_line']}" if link["source_line"] else ""
            lines.append(f"      {link['source_file']}{line}")
    if not around["links"]:
        lines.append("  (no links)")
    if around["omitted"]:
        lines.append(f"  ... and {around['omitted']} more (raise the limit)")
    for name, error in around["unread"].items():
        lines.append(f"  corpus {name} could not be read: {error}")
    return "\n".join(lines)


def link_record(link: Link) -> dict:
    """``link`` as an entry of a nodes-and-links document."""
    record = asdict(link)
    return {"source": record.pop("src"), "target": record.pop("dst"), **record}


def links_of(
    doc: LinkDocument, *, extractors: Iterable[LinkExtractor] = DFLT_EXTRACTORS
) -> list[Link]:
    """The links of one document: each target once per type, at its first line."""
    links = (link for extract in extractors for link in extract(doc))
    return _once(links)


def _once(links: Iterable[Link]) -> list[Link]:
    """One link per ``(src, dst, type)``; no ``mentions`` beside a typed link."""
    first: dict[tuple, Link] = {}
    for link in links:
        first.setdefault((link.src, link.dst, link.type), link)
    typed = {frozenset((s, d)) for s, d, type_ in first if type_ != MENTIONS}
    return [
        link
        for (s, d, type_), link in first.items()
        if s != d and (type_ != MENTIONS or frozenset((s, d)) not in typed)
    ]


def make_graph(
    docs: Iterable[tuple[LinkDocument, dict]],
    *,
    extractors: Iterable[LinkExtractor] = DFLT_EXTRACTORS,
    exclude: Sequence[str] = (),
    follow: bool = True,
) -> LinkGraph:
    """The :class:`LinkGraph` of ``docs`` (``(document, node)`` pairs).

    Links to files under an ``exclude`` pattern are left out, and secrets redacted from
    what the graph keeps of a text: the names of its targets and their labels. With
    ``follow=False`` a target is matched by its path as written, not by where symbolic
    links lead.
    """
    is_excluded = exclusion(exclude)
    extractors = tuple(extractors)
    nodes: dict[str, dict] = {}
    raw: list[Link] = []
    for doc, node in docs:
        nodes[doc.id] = node
        raw += links_of(doc, extractors=extractors)
    index = _Index(nodes, follow=follow)
    by_issue = _issue_nodes(nodes)
    labels: dict[str, str] = {}
    ambiguous: set[str] = set()

    def end(target: str, link: Link) -> str:
        """The node id of one end of ``link``."""
        if target in nodes:
            return by_issue.get(nodes[target].get("issue"), target)
        near = link.src if link.src in nodes else link.dst
        found, is_ambiguous = index.find(target, near=near)
        if found is None or is_ambiguous:
            found = redact_location(found or target)
            if is_ambiguous:
                ambiguous.add(found)
            if not labels.get(found):
                labels[found] = link.label
            return found
        return by_issue.get(nodes[found].get("issue"), found)

    links = []
    for link in raw:
        if any(
            x.startswith("file:") and is_excluded(x[5:]) for x in (link.src, link.dst)
        ):
            continue
        link = replace(link, label=redact_secrets(link.label))
        links.append(replace(link, src=end(link.src, link), dst=end(link.dst, link)))
    links = _once(links)
    for link in links:
        for id_ in (link.src, link.dst):
            if id_ not in nodes:
                nodes[id_] = _outside_node(
                    id_, labels.get(id_, ""), ambiguous=id_ in ambiguous
                )
    return LinkGraph(nodes, links)


# --------------------------------------------------------------------------- #
# The graph of the built corpora, kept until one of them is built again
# --------------------------------------------------------------------------- #

#: ``{cache file: (signature, graph)}`` of this process.
_LOADED: dict[str, tuple[Any, LinkGraph]] = {}


def link_graph(
    corpora: str | Iterable[str] | None = None,
    *,
    refresh: bool = False,
    open_corpus: Callable[[str], Any | None] = open_built_corpus,
    audience: str | None = None,
) -> LinkGraph:
    """The links of the built ``corpora`` (default: every registered one).

    Kept in the cache folder, and read again from the sources when a build changed a
    corpus or the exclude file was edited since, or with ``refresh=True``. A corpus that
    cannot be opened is left out and named in ``unread``. ``LookupError`` when one of
    ``corpora`` is not built.

    ``audience`` (``"relay"``, ``"public"``) says who will see it: only the corpora open to
    them are read, and naming another in ``corpora`` is refused
    (:class:`ir.visibility.NotOpen`). Only what was indexed is then read, not the files, so
    a link has no line, and a bare ``#12`` no repository (but in an issue, which knows its own). A link to a file that is in none of
    the corpora is left out, whether the file is there or not.
    """
    from . import registry
    from .visibility import is_for_others, opened_to, withheld_from

    to_others = is_for_others(audience)
    if to_others:
        withheld_from(audience, ())  # says that the labels cannot be read, and not why
    names = sorted(
        set(registry.registered() if corpora is None else split_names(corpora))
    )
    if to_others and corpora is not None:
        opened_to(audience, names)
    elif to_others:
        withheld = set(withheld_from(audience, names))
        names = [name for name in names if name not in withheld]
    opened, stamps, unread = {}, {}, {}
    for name in names:
        try:
            corpus = open_corpus(name)
            stamps[name] = None if corpus is None else _stamp(corpus)
        except Exception as error:  # a damaged store must not hide the others
            why = "" if to_others else f": {error}"  # it can quote what is on the disk
            unread[name] = redact_secrets(f"{type(error).__name__}{why}")
            continue
        if corpus is not None:
            opened[name] = corpus
        elif corpora is not None:
            raise LookupError(f"no corpus is built under the name {name!r}")
        else:
            del stamps[name]
    exclude = excluded_patterns()
    # what the exclude patterns are relative to is part of what they say
    rules = [_GRAPH_VERSION, exclude, _exclusion_base(), redact_secrets.redact_id]
    signature = json.loads(json.dumps([*rules, stamps, to_others]))
    which = "all" if corpora is None else _digest(names)
    if to_others:
        which = f"others-{_digest(names)}"
    file = cache_dir() / "links" / f"{_digest(rules)}-{which}.json"
    can_keep = None not in stamps.values() and not unread
    if can_keep and not refresh:
        if (loaded := _LOADED.get(str(file))) and loaded[0] == signature:
            return loaded[1]
        if (graph := _read_graph(file, signature)) is not None:
            _LOADED[str(file)] = (signature, graph)
            return graph
    read = documents(opened, exclude=exclude, read_files=not to_others)
    graph = make_graph(read, exclude=exclude, follow=not to_others)
    if to_others:
        graph = _without_other_files(graph)
    if can_keep:
        _write_graph(file, signature, graph)
        _LOADED[str(file)] = (signature, graph)
    return replace(graph, unread=unread) if unread else graph


def _stamp(corpus: Any) -> list | None:
    """What changes with the records of ``corpus``, or with how its files may be quoted."""
    written = corpus.store.write_stamp()
    return written and [written, corpus.store.get_config().get("redact", "?")]


def real_path(path: str | Path) -> str:
    """Where the symbolic links of ``path`` lead; itself when no file can have that name."""
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return str(path)


def _without_other_files(graph: LinkGraph) -> LinkGraph:
    """``graph`` without the files that no indexed thing answers to, and their links.

    One that several answer to stays: they are indexed, and give its path themselves.
    """
    nodes = {
        id_: node
        for id_, node in graph.nodes.items()
        if node["indexed"] or node["ambiguous"] or not id_.startswith("file:")
    }
    links = [x for x in graph.links if x.src in nodes and x.dst in nodes]
    return replace(graph, nodes=nodes, links=links)


def _exclusion_base() -> str | None:
    from .sources import _projects_root

    try:
        return str(_projects_root().resolve())
    except (OSError, RuntimeError):
        return None


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16]


def _read_graph(file: Path, signature: Any) -> LinkGraph | None:
    """The graph kept in ``file``, if it is the one of ``signature``."""
    try:
        kept = json.loads(file.read_text(encoding="utf-8"))
        if kept["signature"] == signature:
            links = [Link(*row) for row in kept["links"]]
            return LinkGraph({n["id"]: n for n in kept["nodes"]}, links)
    except (OSError, ValueError, KeyError, TypeError):
        pass  # absent or damaged: it is derived
    return None


def _write_graph(file: Path, signature: Any, graph: LinkGraph) -> None:
    """Keep ``graph``, and drop the graphs of other exclude rules and the oldest ones."""
    from .store import _write_atomically

    kept = {
        "signature": signature,
        "nodes": list(graph.nodes.values()),
        "links": [list(asdict(link).values()) for link in graph.links],
    }
    # Its titles and labels come from the files themselves, so it is for their owner only.
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        file.parent.chmod(0o700)  # one that was there before
    _write_atomically(file, json.dumps(kept).encode("utf-8"), private=True)
    rules = file.name.partition("-")[0]
    default = f"{rules}-all.json"
    others = [
        f for f in file.parent.glob("*-*.json") if f.name not in (file.name, default)
    ]
    with contextlib.suppress(OSError):  # another process is at it
        others.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        of_these_rules = [f for f in others if f.name.startswith(f"{rules}-")]
        room = _MAX_KEPT - (file.name != default)
        for old in set(others) - set(of_these_rules[:room]):
            old.unlink()
        for left in file.parent.glob(".*.tmp"):  # by a process that was killed
            if time.time() - left.stat().st_mtime > _TEMPORARY_FOR:
                left.unlink()


def ego(
    node_id: str,
    *,
    depth: int = 1,
    types: Iterable[str] | None = None,
    limit: int = DFLT_LIMIT,
    graph: LinkGraph | None = None,
) -> dict:
    """:meth:`LinkGraph.ego` in ``graph`` (default: :func:`link_graph` of every corpus).

    >>> docs = [LinkDocument("n:a", "see [[b]]"), LinkDocument("n:b", "# The other")]
    >>> node = lambda d: _node_of(d, "n", d.id[2:], path=None)
    >>> around = ego("n:b", graph=make_graph([(d, node(d)) for d in docs]))
    >>> [n["title"] for n in around["nodes"]]
    ['The other', 'a']
    >>> [(x["source"], x["type"], x["target"]) for x in around["links"]]
    [('n:a', 'mentions', 'n:b')]
    """
    graph = link_graph() if graph is None else graph
    return graph.ego(node_id, depth=depth, types=types, limit=limit)
