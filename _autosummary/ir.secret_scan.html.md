# ir.secret_scan

Find and redact credential-shaped strings in text that is about to be indexed.

Only formats with a recognisable prefix are matched, so ordinary prose, hashes and
identifiers are left alone. This is a floor against a token pasted into a note, not
a guarantee that an index holds no secret: a password in a sentence is not seen,
nor is the middle of a private key split across chunks.

### Module Attributes

| [`SECRET_PATTERNS`](#ir.secret_scan.SECRET_PATTERNS)   | `kind -> pattern`.   |
|--------------------------------------------------------------------|----------------------|

### Functions

| [`redact_secrets`](#ir.secret_scan.redact_secrets)(text, \*[, patterns])   | `text` with each secret replaced by `[redacted <kind>]`.            |
|-----------------------------------------------------------------------------------------|---------------------------------------------------------------------|
| [`redact_values`](#ir.secret_scan.redact_values)(value, redact)           | `redact` applied to every string inside `value` (keys included).    |
| [`secret_kinds`](#ir.secret_scan.secret_kinds)(text, \*[, patterns])     | The kinds of secret found in `text` (never the secrets themselves). |

### ir.secret_scan.SECRET_PATTERNS *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Pattern](https://docs.python.org/3/library/re.html#re.Pattern)]* *= {'api-key-sk': re.compile('\\\\bsk-(?=[A-Za-z_-]{0,64}\\\\d)[A-Za-z0-9_-]{32,}'), 'aws-access-key': re.compile('\\\\b(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'github-token': re.compile('\\\\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\\\\b'), 'google-api-key': re.compile('\\\\bAIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('\\\\bhf_[A-Za-z0-9]{34,}\\\\b'), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\]\*(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+)\*(?:[A-Za-z0-9+/=]{16,}(?:(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-Za-z0-9+/=])))+(?:[A-Za-z0-9+/=]\*(?:\\\\\\\\n|\\\\\\), 'pypi-token': re.compile('\\\\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}'), 'slack-token': re.compile('\\\\bxox[abprs]-[A-Za-z0-9-]{20,}'), 'stripe-key': re.compile('\\\\b[sr]k_live_[0-9a-zA-Z]{24,}\\\\b')}*

`kind -> pattern`. Extend by passing your own mapping as `patterns=`.

### ir.secret_scan.redact_secrets(text, \*, patterns={'api-key-sk': re.compile('\\\\bsk-(?=[A-Za-z_-]{0, 64}\\\\d)[A-Za-z0-9_-]{32, }'), 'aws-access-key': re.compile('\\\\b(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'github-token': re.compile('\\\\b(?:gh[pousr]_[A-Za-z0-9]{36, }|github_pat_[A-Za-z0-9_]{60, })\\\\b'), 'google-api-key': re.compile('\\\\bAIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('\\\\bhf_[A-Za-z0-9]{34, }\\\\b'), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\]\*(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+)\*(?:[A-Za-z0-9+/ = ]{16, }(?: (?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-Za-z0-9+/ = ])))+(?:[A-Za-z0-9+/=]\*(?:\\\\\\\\n|\\\\\\), 'pypi-token': re.compile('\\\\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50, }'), 'slack-token': re.compile('\\\\bxox[abprs]-[A-Za-z0-9-]{20, }'), 'stripe-key': re.compile('\\\\b[sr]k_live_[0-9a-zA-Z]{24, }\\\\b')})

`text` with each secret replaced by `[redacted <kind>]`.

```pycon
>>> redact_secrets("use AKIA" + "A" * 16 + " here")
'use [redacted aws-access-key] here'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.secret_scan.redact_values(value, redact)

`redact` applied to every string inside `value` (keys included).

Sets become lists, as they would when stored.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ir.secret_scan.secret_kinds(text, \*, patterns={'api-key-sk': re.compile('\\\\bsk-(?=[A-Za-z_-]{0, 64}\\\\d)[A-Za-z0-9_-]{32, }'), 'aws-access-key': re.compile('\\\\b(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'github-token': re.compile('\\\\b(?:gh[pousr]_[A-Za-z0-9]{36, }|github_pat_[A-Za-z0-9_]{60, })\\\\b'), 'google-api-key': re.compile('\\\\bAIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('\\\\bhf_[A-Za-z0-9]{34, }\\\\b'), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\]\*(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+)\*(?:[A-Za-z0-9+/ = ]{16, }(?: (?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-Za-z0-9+/ = ])))+(?:[A-Za-z0-9+/=]\*(?:\\\\\\\\n|\\\\\\), 'pypi-token': re.compile('\\\\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50, }'), 'slack-token': re.compile('\\\\bxox[abprs]-[A-Za-z0-9-]{20, }'), 'stripe-key': re.compile('\\\\b[sr]k_live_[0-9a-zA-Z]{24, }\\\\b')})

The kinds of secret found in `text` (never the secrets themselves).

```pycon
>>> secret_kinds("key = AKIA" + "A" * 16), secret_kinds("nothing here")
(['aws-access-key'], [])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
