r"""The fields at the head of a Markdown file, read without a YAML parser.

Notes, agents and catalogue cards often begin with a block of fields between two
``---`` lines. :func:`split_front_matter` reads it into a dict, and :func:`lift` picks
the fields a corpus keeps, renamed or put into a pattern:

>>> fields, body = split_front_matter('''---
... name: acme/rope
... about: Ropes: strong ones.
... tags: [knots, "sails, big"]
... stars: 12
... ---
... # Rope
... ''')
>>> fields
{'name': 'acme/rope', 'about': 'Ropes: strong ones.', 'tags': ['knots', 'sails, big'], 'stars': 12}
>>> body
'# Rope\n'
>>> lift(fields, ["tags", "description=about", "url=https://example.org/{name}", "gone"])
{'tags': ['knots', 'sails, big'], 'description': 'Ropes: strong ones.', 'url': 'https://example.org/acme/rope'}

It reads the flat part of YAML that people write by hand, and more kindly than YAML
does: a value may hold ``: `` or start with a backtick. Whole numbers are numbers; a
decimal stays text, since ``1.10`` is as often a version. A nested mapping is not read.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

_KEY = re.compile(r"^([A-Za-z_][\w-]*)\s*:(?!//)\s*(.*)$")
_BLOCK_MARKS = frozenset({"", ">", ">-", ">+", "|", "|-", "|+"})
_ITEM = re.compile(r"^\s*-\s+(.*)$")
_INTEGER = re.compile(r"-?(?:0|[1-9]\d{0,17})")
_LIST_ITEM = re.compile(r"""\s*("[^"]*"|'(?:[^']|'')*'|[^,]*)\s*(?:,|$)""")
_MAPPING = re.compile(r"^\s+[A-Za-z_][\w-]*:(?:\s|$)")
#: What is kept (a quoted value, whatever it holds, and a list item that is one
#: ``#hashtag``), or a comment, up to the end of its line.
_KEPT_OR_COMMENT = re.compile(
    r"""((?:^[ \t]*(?:-[ \t]+)?|[\[,]\s*)(?:"[^"]*"|'(?:[^']|'')*')"""
    r"""|[\[,][ \t]*\#\w[^\s,\]]*(?=[ \t]*[,\]])|^[ \t]*-[ \t]+\#\w\S*$)"""
    r"""|(?:^|(?<=\s))\#.*$""",
    re.MULTILINE,
)
_PLACE = re.compile(r"\{([A-Za-z_][\w-]*)\}")
_CONSTANTS = {"true": True, "false": False, "null": None, "~": None}


def unquote(value: str) -> str:
    """``value`` without one matched pair of YAML quotes (``''`` inside single quotes is ``'``)."""
    v = value.strip()
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == v[-1] == '"':
        return v[1:-1]
    return v


def _uncommented(value: str) -> str:
    """``value`` (of one or more lines) without comments; a ``#`` in quotes or a word stays.

    >>> _uncommented("12 # a dozen"), _uncommented('"a # b" # c'), _uncommented("x#y")
    ('12 ', '"a # b" ', 'x#y')
    """
    return _KEPT_OR_COMMENT.sub(lambda m: m.group(1) or "", value)


def _scalar(value: str) -> Any:
    v = value.strip()
    if v.lower() in _CONSTANTS:
        return _CONSTANTS[v.lower()]
    return int(v) if _INTEGER.fullmatch(v) else unquote(v)


def _items(lines: Iterable[str]) -> list[str] | None:
    """The items of a block list, each with the lines that continue it; else ``None``."""
    items: list[str] = []
    for line in lines:
        if m := _ITEM.match(line):
            items.append(m.group(1))
        elif items:
            items[-1] += " " + line.strip()
        else:
            return None
    return items


def _value(first: str, more: list[str]) -> Any:
    """What a key holds: ``first`` is the rest of its line, ``more`` the lines under it."""
    if _uncommented(first).strip() in _BLOCK_MARKS - {
        ""
    }:  # a text: ``#`` is no comment
        return " ".join(line.strip() for line in more if line.strip()) or None
    first, *more = _uncommented("\n".join([first, *more])).split("\n")
    lines = [line for line in more if line.strip()]
    if not first.strip():
        if not lines or _MAPPING.match(lines[0]):  # empty, or nested: not read
            return None
        if (items := _items(lines)) is not None:
            return [_scalar(item) for item in items if item.strip()]
    whole = " ".join(line.strip() for line in [first, *lines]).strip()
    if whole.startswith("[") and whole.endswith("]"):
        found = (m.group(1) for m in _LIST_ITEM.finditer(whole[1:-1]))
        return [_scalar(item) for item in found if item.strip()]
    return _scalar(whole)


def _as_written(lines: Iterable[str]) -> dict[str, tuple[str, list[str]]]:
    """``{key: (the rest of its line, the lines under it)}`` of the lines of a block."""
    found: dict[str, tuple[str, list[str]]] = {}
    key = None
    for line in lines:
        line = line.rstrip()
        if line.startswith("#"):
            continue
        is_under = line[:1] in (" ", "\t", "", "]") or _ITEM.match(line)
        if m := None if is_under else _KEY.match(line):
            key = m.group(1) if m.group(1) not in found else None  # the first counts
            if key:
                found[key] = (m.group(2).strip(), [])
        elif is_under and key is not None:
            found[key][1].append(line)
        else:  # something this does not read
            key = None
    return found


def split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    r"""``(fields, body)`` of a Markdown text (``({}, text)`` when it has no front matter).

    ``text`` must start at the top of the file: a ``---`` rule further down is not front
    matter, and neither is a block that is never closed.

    >>> split_front_matter("---\ntags:\n- a\n- b\nnote: >-\n  two\n  lines\n---\nbody")
    ({'tags': ['a', 'b'], 'note': 'two lines'}, 'body')
    >>> split_front_matter("no fields here")
    ({}, 'no fields here')
    """
    lines = (text or "").lstrip("\ufeff").splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = next((i for i, x in enumerate(lines[1:], 1) if x.strip() == "---"), None)
    if end is None:
        return {}, text
    found = _as_written(lines[1:end])
    return {k: _value(*v) for k, v in found.items()}, "".join(lines[end + 1 :])


def written_text(text: str, key: str) -> str:
    r"""The text of one field as it is written, never a list or a number (``""`` if none).

    Unlike :func:`split_front_matter` it reads the head of a file that was cut off before
    the end of its front matter.

    >>> written_text("---\nnote: >-\n  two\n  lines\nother: 1", "note")
    'two lines'
    """
    lines = (text or "").lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    end = next((i for i, x in enumerate(lines[1:], 1) if x.strip() == "---"), None)
    first, more = _as_written(lines[1:end]).get(key, ("", []))
    words = [*([] if first in _BLOCK_MARKS else [first]), *(x.strip() for x in more)]
    return unquote(" ".join(w for w in words if w))


def lifted_names(keys: Iterable[str]) -> list[str]:
    """The names :func:`lift` gives its fields.

    >>> lifted_names(["tags", "description=about"])
    ['tags', 'description']
    """
    return [key.partition("=")[0].strip() for key in keys]


def lift(fields: Mapping[str, Any], keys: Iterable[str]) -> dict[str, Any]:
    """The ``keys`` of ``fields``, each ``name``, ``name=other`` or ``name=pattern {other}``.

    A key whose field is missing or empty is left out, also when a pattern names it.
    """
    out: dict[str, Any] = {}
    for key in keys:
        name, renamed, source = (part.strip() for part in key.partition("="))
        source = source if renamed else name
        needed = _PLACE.findall(source)
        if any(fields.get(n) in (None, "", []) for n in needed or [source]):
            continue
        out[name] = (
            _PLACE.sub(lambda m: str(fields[m.group(1)]), source)
            if needed
            else fields[source]
        )
    return out
