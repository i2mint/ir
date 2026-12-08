"""Find and redact credential-shaped strings in text that is about to be indexed.

Only formats with a recognisable prefix are matched, so ordinary prose, hashes and
identifiers are left alone. This is a floor against a token pasted into a note, not
a guarantee that an index holds no secret: a password in a sentence is not seen,
nor is the middle of a private key split across chunks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

#: ``kind -> pattern``. Extend by passing your own mapping as ``patterns=``.
SECRET_PATTERNS: Mapping[str, re.Pattern] = {
    "private-key": re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
        r"[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    ),
    "aws-access-key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "github-token": re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b"
    ),
    # A digit is required: a long hyphenated slug starting "sk-" is not a key.
    "api-key-sk": re.compile(r"\bsk-(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{32,}"),
    "stripe-key": re.compile(r"\b[sr]k_live_[0-9a-zA-Z]{24,}\b"),
    "slack-token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{20,}"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}"),
    "huggingface-token": re.compile(r"\bhf_[A-Za-z0-9]{34,}\b"),
    "pypi-token": re.compile(r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}"),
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


def redact_values(value: Any, redact) -> Any:
    """``redact`` applied to every string inside ``value`` (dicts, lists, tuples)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, Mapping):
        return {k: redact_values(v, redact) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(redact_values(v, redact) for v in value)
    return value
