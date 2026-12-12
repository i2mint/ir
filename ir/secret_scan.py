"""Find and redact credential-shaped strings in text that is about to be indexed.

Only formats with a recognisable prefix are matched, so ordinary prose, hashes and
identifiers are left alone. This is a floor against a token pasted into a note, not
a guarantee that an index holds no secret: a password in a sentence is not seen.
Text is redacted whole, before it is cut into chunks, so a key or token cannot be
split across chunks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

# Space in a key block: real newlines, or the ``\n`` of a key held in a string.
_GAP = r"(?:\\n|\\r|\s)"
# Exactly one line ending. A header line ends here and not at the next ``_GAP``, so
# its trailing spaces cannot also be matched by the gap: that overlap was quadratic.
_EOL = r"(?:\\r\\n|\\n|\\r|\r\n|\n|\r)"
_BASE64 = r"[A-Za-z0-9+/=]"
_KEY_END = r"-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
# Not after a letter or digit. ``\b`` also fails after ``_``, which hid a token glued
# to a word (``my_ghp_...``).
_START = r"(?<![A-Za-z0-9])"
# A PEM body line: 40-76 base64 characters, optionally quoted (``> ``, ``# ``).
_PEM_LINE = r"[ \t>#]*[A-Za-z0-9+/]{40,76}[ \t]*\r?\n"
_PEM_LAST = r"[ \t>#]*[A-Za-z0-9+/]{2,76}={0,2}[ \t]*\r?(?:\n|\Z)"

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
    # npm_ and hf_ also start ordinary identifiers: a real token has a digit.
    "npm-token": re.compile(
        rf"{_START}npm_(?=[A-Za-z]{{0,35}}\d)[A-Za-z0-9]{{36}}(?![A-Za-z0-9])"
    ),
    # A digit is required: a long hyphenated slug starting "sk-" is not a key.
    "api-key-sk": re.compile(
        rf"{_START}sk-(?=[A-Za-z_-]{{0,64}}\d)[A-Za-z0-9_-]{{32,}}"
    ),
    "elevenlabs-key": re.compile(rf"{_START}sk_[a-f0-9]{{48}}\b"),
    "stripe-key": re.compile(rf"{_START}[sr]k_live_[0-9a-zA-Z]{{24,}}"),
    "slack-token": re.compile(rf"{_START}xox[abprs]-[A-Za-z0-9-]{{20,}}"),
    "slack-webhook": re.compile(
        r"https://hooks\.slack\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20,}"
    ),
    "google-api-key": re.compile(rf"{_START}AIza[0-9A-Za-z_-]{{35}}"),
    "huggingface-token": re.compile(
        rf"{_START}hf_(?=[A-Za-z]{{0,33}}\d)[A-Za-z0-9]{{34,}}"
    ),
    "pypi-token": re.compile(rf"{_START}pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{{50,}}"),
    "age-secret-key": re.compile(r"AGE-SECRET-KEY-1[0-9A-Z]{58}"),
    # Starts only at the beginning of a run of token characters, so a run is scanned once.
    "jwt": re.compile(
        r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    ),
    # Only the ``user:password`` of ``scheme://user:password@host``; the host stays.
    "url-credentials": re.compile(
        r"(?<=://)[^\s/:@\[\]]{1,128}:[^\s/@\[\]]{1,256}(?=@[A-Za-z0-9._\[-])"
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


def redact_secrets(
    text: str, *, patterns: Mapping[str, re.Pattern] = SECRET_PATTERNS
) -> str:
    """``text`` with each secret replaced by ``[redacted <kind>]``.

    >>> redact_secrets("use AKIA" + "A" * 16 + " here")
    'use [redacted aws-access-key] here'
    """
    for kind, pattern in patterns.items():
        text = pattern.sub(f"[redacted {kind}]", text)
    return text


#: Identity of the default redaction: bump it when the patterns change, so that
#: the next build looks again at what is already indexed.
redact_secrets.redact_id = "secrets-2"


def redact_values(value: Any, redact) -> Any:
    """``redact`` applied to every string inside ``value`` (keys included).

    Sets become lists, as they would when stored.
    """
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, Mapping):
        return {
            redact_values(k, redact): redact_values(v, redact) for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [redact_values(v, redact) for v in value]
        if hasattr(value, "_make"):  # a namedtuple
            return value._make(items)
        return tuple(items) if isinstance(value, tuple) else items
    return value
