"""Find and redact credential-shaped strings in text that is about to be indexed.

Only formats with a recognisable prefix are matched, so ordinary prose, hashes and
identifiers are left alone. This is a floor against a token pasted into a note, not
a guarantee that an index holds no secret: a password in a sentence is not seen.
Text is redacted whole, before it is cut into chunks, so a key or token cannot be
split across chunks.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Mapping
from typing import Any

# Space in a key block: real newlines, or the ``\n`` of a key held in a string.
_GAP = r"(?:\\n|\\r|\s)"
# Exactly one line ending. A header line ends here and not at the next ``_GAP``, so
# its trailing spaces cannot also be matched by the gap: that overlap was quadratic.
_EOL = r"(?:\\r\\n|\\n|\r\n|\n)"
_BASE64 = r"[A-Za-z0-9+/=]"
_KEY_END = r"-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
# Not after a letter or digit. ``\b`` also fails after ``_``, which hid a token glued
# to a word (``my_ghp_...``).
_START = r"(?<![A-Za-z0-9])"
# A PEM body line: 40-76 base64 characters, optionally quoted (``> ``, ``# ``).
_PEM_LINE = r"[ \t>#]*[A-Za-z0-9+/]{40,76}[ \t]*\r?\n"
_PEM_LAST = r"[ \t>#]*[A-Za-z0-9+/]{2,76}={0,2}[ \t]*\r?(?:\n|\Z)"

# A whole password that only stands for one.
# Bounded and without whitespace: a long run of ``{`` must not make the scan quadratic.
# An environment-variable reference is upper-case (``$DB_PASSWORD``): ``$uperS3cret`` is
# a password.
_PLACEHOLDER_PASSWORD = (
    r"(?:(?i:pass(?:word|wd)?|secret|changeme|example|your[-_]?(?:password|pass|secret|key|token)"
    r"|x{3,})|\*{3,}|\.{3,}"
    r"|<[A-Za-z_][A-Za-z0-9_-]{0,63}>|\{[A-Za-z_][A-Za-z0-9_-]{0,63}\}"
    r"|\$\{[A-Za-z_][A-Za-z0-9_-]{0,63}\}|\$[A-Z_][A-Z0-9_]{0,63}"
    r"|%[A-Za-z_][A-Za-z0-9_]{0,63}%)"
)

#: ``kind -> pattern``. Extend by passing your own mapping as ``patterns=``.
SECRET_PATTERNS: Mapping[str, re.Pattern] = {
    # The header must be followed by key material: code that only names the header
    # is left alone.
    "private-key": re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
        rf"{_GAP}+(?:[A-Za-z-]+: [^\n\\\r]*{_EOL}{_GAP}*)*"
        rf"(?:{_BASE64}{{16,}}(?:{_GAP}+|(?!{_BASE64})))+"
        rf"(?:{_BASE64}*{_GAP}*{_KEY_END})?"
    ),
    # Key material with no header, as when the header sits in an earlier chunk or
    # was never indexed: several consecutive full base64 lines.
    "pem-body": re.compile(
        rf"(?m)^(?=[^\n]*[A-Z])(?=[^\n]*[a-z])(?:{_PEM_LINE}){{3,}}(?:{_PEM_LAST})?"
    ),
    "aws-access-key": re.compile(rf"{_START}(?:AKIA|ASIA)[0-9A-Z]{{16}}\b"),
    "github-token": re.compile(
        rf"{_START}(?:gh[pousr]_[A-Za-z0-9]{{36,}}|github_pat_[A-Za-z0-9_]{{60,}})"
    ),
    "gitlab-token": re.compile(rf"{_START}glpat-[A-Za-z0-9_-]{{20,}}"),
    # npm_ also starts ordinary identifiers: a real token has a digit.
    "npm-token": re.compile(
        rf"{_START}npm_(?=[A-Za-z]{{0,35}}\d)[A-Za-z0-9]{{36}}(?![A-Za-z0-9])"
    ),
    # A digit is required in the first 64 characters. A lower-case token of three or more
    # hyphenated words (``sk-learn-pipeline-1-2-user-guide-...``) is a docs slug, not a
    # key, unless one of its segments is a 7+ character mix of letters and digits (random
    # key material: ``sk-helicone-3y2dwva-...``, a hex key followed by words). A key's
    # other segments (``sk-or-v1-<hex>``, ``sk-lf-<uuid>``) are not words. The lookaheads
    # are bounded so a run of ``sk-`` prefixes is scanned in linear time.
    "api-key-sk": re.compile(
        rf"{_START}sk-(?=[A-Za-z_-]{{0,64}}\d)"
        r"(?!(?=[a-z0-9_-]{32,300}(?![A-Za-z0-9_-]))"
        r"(?=(?:[a-z0-9_-]{0,100}?(?<![a-z0-9])[a-z]{3,}(?![a-z0-9])){3})"
        r"(?![a-z0-9_-]{0,300}?(?<![a-z0-9])(?=[a-z0-9]{7})(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])))"
        r"[A-Za-z0-9_-]{32,}"
    ),
    "elevenlabs-key": re.compile(rf"{_START}sk_[a-f0-9]{{48}}\b"),
    "stripe-key": re.compile(rf"{_START}[sr]k_live_[0-9a-zA-Z]{{24,}}"),
    "slack-token": re.compile(rf"{_START}xox[abprs]-[A-Za-z0-9-]{{20,}}"),
    "slack-webhook": re.compile(
        r"https://hooks\.slack\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20,}"
    ),
    "google-api-key": re.compile(rf"{_START}AIza[0-9A-Za-z_-]{{35}}"),
    "huggingface-token": re.compile(rf"{_START}hf_[A-Za-z0-9]{{34}}(?![A-Za-z0-9])"),
    "pypi-token": re.compile(rf"{_START}pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{{50,}}"),
    "age-secret-key": re.compile(r"AGE-SECRET-KEY-1[0-9A-Z]{58}"),
    # Starts only at the beginning of a run of token characters, so a run is scanned once.
    "jwt": re.compile(
        r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    ),
    # Only the ``user:password`` of ``scheme://user:password@host``; the host stays.
    # A password that is plainly a placeholder (``pass``, ``<password>``, ``${DB_PASSWORD}``,
    # ``xxxx``) is documentation of a form, not a credential, and is left in place.
    "url-credentials": re.compile(
        r"(?<=://)[^\s/:@\[\]]{1,128}:" + rf"(?!{_PLACEHOLDER_PASSWORD}(?=@))"
        r"[^\s/@\[\]]{1,256}(?=@[A-Za-z0-9._\[-])"
    ),
}


def secret_kinds(
    text: str, *, patterns: Mapping[str, re.Pattern] = SECRET_PATTERNS
) -> list[str]:
    """The kinds of secret found in ``text`` (never the secrets themselves).

    >>> secret_kinds("key = AKIA" + "A" * 16), secret_kinds("nothing here")
    (['aws-access-key'], [])
    """
    return [kind for kind, pattern in patterns.items() if pattern.search(text)]


#: The word :func:`redact_secrets` leaves in place of a secret: ``[redacted <kind>]``.
REDACTED_MARK = "redacted"


def redact_secrets(
    text: str, *, patterns: Mapping[str, re.Pattern] = SECRET_PATTERNS
) -> str:
    """``text`` with each secret replaced by ``[redacted <kind>]``.

    >>> redact_secrets("use AKIA" + "A" * 16 + " here")
    'use [redacted aws-access-key] here'
    """
    for kind, pattern in patterns.items():
        text = pattern.sub(f"[{REDACTED_MARK} {kind}]", text)
    return text


# --------------------------------------------------------------------------- #
# The broad detector: what may be a secret the known formats do not name
# --------------------------------------------------------------------------- #

#: Shannon entropy, in bits per character, from which a run of characters reads as random:
#: 32 random letters and digits have about 4.5, a long identifier about 4.
_MIN_ENTROPY = 4.2
#: The same for masking an id, where a name masked for nothing costs little: 32 random
#: characters of base32, or of lower case and digits, seldom have less than 3.7.
_MIN_ENTROPY_TO_MASK = 3.7

_SECRET_NAME = (
    r"(?P<name>(?i:password|passwd|passphrase|pwd|(?<![a-z])pass|secret|token|credential"
    r"|(?:api|access|private|auth|account|encryption|signing)[ _-]?key))"
    r"(?P<suffix>[A-Za-z0-9_-]{0,32}|(?i:[ ]key))"
)
#: Looked at, not consumed: under ``secrets:`` the next line has a name of its own.
_VALUE = r"(?=(?P<value>[^\s\"'`,;(){}\[\]<>|*]{6,256}))"
_NAMED_VALUES = (
    # ``password: x``, ``**API key**: x``, ``| token | x |``, ``DB_PASS="x"``,
    # ``<secret>x</secret>``, or the value on the next line. Every repetition is bounded,
    # so the scan stays linear.
    re.compile(
        _SECRET_NAME + r"[*_`\"' \t|]{0,6}(?:=>|:=|[:=|>])[*_`\"' \t|]{0,6}"
        r"(?:\r?\n[ \t]{0,8})?" + _VALUE
    ),
    # ``--password x``
    re.compile(r"(?<![^\s\"'`])--?[a-z-]{0,24}" + _SECRET_NAME + r"[ ][\"']?" + _VALUE),
)
#: What a name ends with when it holds something about a secret and not the secret.
_ABOUT_A_SECRET = re.compile(
    r"(?i)(?:i[sz]e|i[sz]er|i[sz]ation|s|[_-]?(?:path|file|dir|url|uri|hash|id|type|name"
    r"|len|length|count|limit|model))$"
)
#: The plurals that do hold secrets (``tokens`` and ``keys`` are mostly counted).
_PLURAL = re.compile(r"(?i)(?:password|credential)s")
#: What can be digits only.
_MAY_BE_DIGITS = re.compile(r"(?i)password|passwd|passphrase|pwd|pass")
#: But a ``pass`` is often no password: ``second pass: 1000000 rows``, ``passed: 123456``.
_PASS_OVER_DATA = re.compile(r"(?i)(?<=[a-z0-9] )pass:|pass(?:ed|ing|enger)\b")
#: Nor is a decimal, a date or a time (``pass_rate: 0.9123``). Kept narrow: a password
#: such as ``4815:1623`` must not read as one.
_MEASURE = re.compile(
    r"\d{1,3}\.\d+[.%]?|(?:19|20)\d\d-[01]\d-[0-3]\d\.?|[0-2]?\d(?::[0-5]\d){1,2}\.?"
)
_ENV_REFERENCE = re.compile(r"\$[a-z_][a-z0-9_]*")
_PLACEHOLDER = re.compile(_PLACEHOLDER_PASSWORD)
_DOTTED_NAME = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")

_RANDOM_RUN = re.compile(r"(?<![A-Za-z0-9_+=/-])[A-Za-z0-9_+=/-]{32,}")
#: A piece of a run between its separators: a token joined to a word (``invite-<token>``).
_RANDOM_PIECE = re.compile(r"[A-Za-z0-9]{32,}")
_HASH = re.compile(r"[0-9a-f-]+|sha(?:1|256|384|512)-.*", re.DOTALL)
_WORD_PART = re.compile(r"(?<![A-Za-z0-9+])[A-Za-z]?[a-z]{3,}(?![A-Za-z0-9+])")
_KEY_LINE = re.compile(
    r"(?m)^[ \t>#*-]{0,16}([A-Za-z0-9+/]{60,76}={0,2})[ \t]{0,16}\r?$"
)


def _entropy(run: str) -> float:
    """Shannon entropy of ``run``'s characters, in bits per character."""
    counts, n = Counter(run).values(), len(run)
    return -sum(c / n * math.log2(c / n) for c in counts)


def _is_about_a_pass(match: re.Match) -> bool:
    """Whether a digits-only value belongs to a pass over data or a test that passed."""
    name, value = match.group("name", "value")
    return name.lower() == "pass" and bool(
        _PASS_OVER_DATA.match(match.string, match.start("name"))
        or _MEASURE.fullmatch(value)
    )


def _is_named_value(match: re.Match) -> bool:
    """Whether what a password-like name is given could be one: not a word or a link."""
    name, suffix, value = match.group("name", "suffix", "value")
    if _ABOUT_A_SECRET.search(suffix) and not _PLURAL.fullmatch(name + suffix):
        return False
    may_be_digits = _MAY_BE_DIGITS.fullmatch(name) and not _is_about_a_pass(match)
    return bool(
        (re.search(r"[A-Za-z]", value) or may_be_digits)
        and re.search(r"[0-9]", value)
        and "://" not in value
        and value[0] not in "/~"
        and not _PLACEHOLDER.fullmatch(value)
        and not _ENV_REFERENCE.fullmatch(value)
        and not _DOTTED_NAME.fullmatch(value)
    )


def _is_random(run: str) -> bool:
    """Whether ``run`` reads as a random token, and not a hash, a path or an identifier."""
    if _HASH.fullmatch(run) or not re.search("[0-9]", run):
        return False
    if not re.search("[A-Z]", run):  # lower case and digits: only without separators
        return run.isalnum() and _entropy(run) >= _MIN_ENTROPY
    return (
        bool(re.search("[a-z]", run))
        and _entropy(run) >= _MIN_ENTROPY
        and not _WORD_PART.search(run)
    )


def _may_be_token(piece: str) -> bool:
    """Whether letters and digits without a separator may be a token: wider than :func:`_is_random`, to mask by."""
    return (
        bool(_RANDOM_PIECE.fullmatch(piece))
        and bool(re.search("[0-9]", piece) and re.search("[A-Za-z]", piece))
        and not _HASH.fullmatch(piece.lower())
        and _entropy(piece) >= _MIN_ENTROPY_TO_MASK
    )


def suspect_kinds(text: str) -> list[str]:
    """What in ``text`` may be a secret that :data:`SECRET_PATTERNS` does not name.

    Broad on purpose, so it reports things that are no secret; for an audit a person
    reads (:func:`ir.audit.audit_corpus`), never for redacting. What a known pattern
    finds is left out. The kinds: ``named-value`` (a value with a digit, given to
    something called a password, token, secret or key), ``random-string`` (a long run of
    high entropy; a hash is not one) and ``key-line`` (a full base64 line on its own).
    A password made of letters only is not seen: it reads as any other word. Nor is one
    made of digits only after a word and ``pass:`` (``db pass: <digits>``), which reads as
    ``second pass: 1000000 rows``, or after ``passed``, ``passing`` or ``passenger``, or
    given to a ``pass`` in the shape of a decimal, a date or a time. Nor is any after a
    ``pass`` joined to a word (``DBPASS``), which could be ``bypass`` or ``compass``.

    Nor are these seen: a value under 6 characters; what follows ``secrets:``,
    ``tokens:`` or ``api_keys:`` (often names or counts); a list under any name, or a
    mapping whose keys are not password-like names (``credentials:`` then ``bob: <x>``);
    and a random string joined by ``/``, ``-``, ``_`` or ``=`` to a lower-case word of
    three letters or more (``notes/<token>.md``, ``session=<token>``), or, when it has no
    capitals, to anything (``a1-<token>``), which is how links and file names are made.
    :func:`mask_random_strings` does mask most of those. A long random string of its own
    is seen wherever it stands, under ``secrets:`` or in a list as well.

    >>> suspect_kinds("db password: " + "hunter" + "2x")
    ['named-value']
    >>> suspect_kinds("password: ${DB_PASSWORD}, token = config.token, max_tokens=4096")
    []
    """
    text = redact_secrets(text)
    found = {
        "named-value": any(
            _is_named_value(m) for p in _NAMED_VALUES for m in p.finditer(text)
        ),
        "random-string": any(map(_is_random, _RANDOM_RUN.findall(text))),
        "key-line": any(
            re.search("[A-Z]", line)
            and re.search("[a-z]", line)
            and re.search("[0-9]", line)
            for line in _KEY_LINE.findall(text)
        ),
    }
    return [kind for kind, is_found in found.items() if is_found]


def mask_random_strings(text: str) -> str:
    """``text`` with each long random string replaced by the start of its hash.

    A string joined to a word is masked too, when 32 letters and digits or more of it
    stand without a separator. Not masked: a joined token whose own ``-``, ``_``, ``+`` or
    ``/`` leaves no 32 in a row (one is enough in a token of 40 characters; about half of
    the base64 ones), which reads as a path; when 32 do stand in a row, only they are
    masked, and the rest of the token stays. Masked without need: a file id of 44
    characters, a hash glued to letters, or a long name with a digit and no separator.

    >>> mask_random_strings("a plain title")
    'a plain title'
    >>> mask_random_strings("notes/" + "Zk3vQ9tLw8XbR2mN" + "c7YpJ5sHd4GfUa1E" + ".md")
    'notes/[random string, sha1 7e394d90].md'
    """

    def mask(match: re.Match) -> str:
        run = match.group()
        if _is_random(run) or _may_be_token(run):
            digest = hashlib.sha1(run.encode()).hexdigest()[:8]
            return f"[random string, sha1 {digest}]"
        # The word a token is joined to clears the whole run: look at each piece.
        return run if _RANDOM_PIECE.fullmatch(run) else _RANDOM_PIECE.sub(mask, run)

    return _RANDOM_RUN.sub(mask, text)


#: How the identity of every version of the default redaction starts.
DEFAULT_REDACT_ID = "secrets-"
#: Identity of the default redaction: bump it when the patterns change, so that
#: the next build looks again at what is already indexed, and repairs what an earlier
#: version redacted too little or too much. (4: the patterns of 3; a build under 3 did
#: not repair what 2 had redacted too much.)
redact_secrets.redact_id = DEFAULT_REDACT_ID + "4"

#: Kinds a *location* (a path or a link) cannot hold: a docs path segment can look like
#: a PEM body, and redacting it breaks the link, the folder counts and filters.
_NOT_IN_LOCATIONS = frozenset({"pem-body", "private-key"})

#: Metadata keys whose value is a filesystem path or a link.
LOCATION_KEYS = (
    "local_path",
    "path",
    "skill_path",
    "filename",
    "url",
    "html_url",
    "link",
)


def redact_location(text: str) -> str:
    """:func:`redact_secrets` for a path or a link: only formats a location can hold.

    The part before any ``?`` or ``#`` is a path, which cannot hold a key-shaped slug or a
    PEM body; a query string or fragment can carry a real key, and gets every pattern.

    >>> redact_location("docs/sk-learn-pipeline-1-2-3-a-very-long-slug-indeed/readme.md")
    'docs/sk-learn-pipeline-1-2-3-a-very-long-slug-indeed/readme.md'
    >>> redact_location("https://bob:" + "hunter" + "2@example.org/x")
    'https://[redacted url-credentials]@example.org/x'
    """
    # Location patterns over the whole text first: a password may hold a ``#`` or ``?``,
    # which would otherwise cut it off from its ``://`` and ``@``.
    text = redact_secrets(
        text,
        patterns={
            k: v for k, v in SECRET_PATTERNS.items() if k not in _NOT_IN_LOCATIONS
        },
    )
    cut = re.search(r"[?#]", text)
    if not cut:
        return text
    return text[: cut.start()] + redact_secrets(text[cut.start() :])


#: The ``by_key`` for :func:`redact_values` when ``redact`` is :func:`redact_secrets`.
LOCATION_REDACTORS = {key: redact_location for key in LOCATION_KEYS}


def redact_values(
    value: Any, redact, *, by_key: Mapping[str, Any] | None = None
) -> Any:
    """``redact`` applied to every string inside ``value`` (keys included).

    A string held under a key of ``by_key`` goes through that key's own redactor
    instead (see :data:`LOCATION_REDACTORS`). Sets become lists, as they would when stored.
    """
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, Mapping):
        return {
            redact_values(k, redact, by_key=by_key): (
                by_key[k](v)
                if by_key and isinstance(k, str) and k in by_key and isinstance(v, str)
                else redact_values(v, redact, by_key=by_key)
            )
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [redact_values(v, redact, by_key=by_key) for v in value]
        if hasattr(value, "_make"):  # a namedtuple
            return value._make(items)
        return tuple(items) if isinstance(value, tuple) else items
    return value
