# ir.secret_scan

Find and redact credential-shaped strings in text that is about to be indexed.

Only formats with a recognisable prefix are matched, so ordinary prose, hashes and
identifiers are left alone. This is a floor against a token pasted into a note, not
a guarantee that an index holds no secret: a password in a sentence is not seen.
Text is redacted whole, before it is cut into chunks, so a key or token cannot be
split across chunks.

### Module Attributes

| [`SECRET_PATTERNS`](#ir.secret_scan.SECRET_PATTERNS)    | `kind -> pattern`.                                                                                                                                                    |
|---------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`REDACTED_MARK`](#ir.secret_scan.REDACTED_MARK)      | `[redacted <kind>]`.                                                                                                                                                  |
| [`DEFAULT_REDACT_ID`](#ir.secret_scan.DEFAULT_REDACT_ID)  | How the identity of every version of the default redaction starts.                                                                                                    |
| [`LOCATION_KEYS`](#ir.secret_scan.LOCATION_KEYS)      | Metadata keys whose value is a filesystem path or a link.                                                                                                             |
| [`LOCATION_REDACTORS`](#ir.secret_scan.LOCATION_REDACTORS) | The `by_key` for [`redact_values()`](#ir.secret_scan.redact_values) when `redact` is [`redact_secrets()`](#ir.secret_scan.redact_secrets). |

### Functions

| [`mask_random_strings`](#ir.secret_scan.mask_random_strings)(text)                  | `text` with each long random string replaced by the start of its hash.                                                    |
|---------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------|
| [`redact_location`](#ir.secret_scan.redact_location)(text)                      | [`redact_secrets()`](#ir.secret_scan.redact_secrets) for a path or a link: only formats a location can hold. |
| [`redact_secrets`](#ir.secret_scan.redact_secrets)(text, \*[, patterns])       | `text` with each secret replaced by `[redacted <kind>]`.                                                                  |
| [`redact_values`](#ir.secret_scan.redact_values)(value, redact, \*[, by_key]) | `redact` applied to every string inside `value` (keys included).                                                          |
| [`secret_kinds`](#ir.secret_scan.secret_kinds)(text, \*[, patterns])         | The kinds of secret found in `text` (never the secrets themselves).                                                       |
| [`suspect_kinds`](#ir.secret_scan.suspect_kinds)(text)                        | What in `text` may be a secret that [`SECRET_PATTERNS`](#ir.secret_scan.SECRET_PATTERNS) does not name.       |

### ir.secret_scan.DEFAULT_REDACT_ID *= 'secrets-'*

How the identity of every version of the default redaction starts.

### ir.secret_scan.LOCATION_KEYS *= ('local_path', 'path', 'skill_path', 'filename', 'url', 'html_url', 'link')*

Metadata keys whose value is a filesystem path or a link.

### ir.secret_scan.LOCATION_REDACTORS *= {'filename': <function redact_location>, 'html_url': <function redact_location>, 'link': <function redact_location>, 'local_path': <function redact_location>, 'path': <function redact_location>, 'skill_path': <function redact_location>, 'url': <function redact_location>}*

The `by_key` for [`redact_values()`](#ir.secret_scan.redact_values) when `redact` is [`redact_secrets()`](#ir.secret_scan.redact_secrets).

### ir.secret_scan.REDACTED_MARK *= 'redacted'*

`[redacted <kind>]`.

* **Type:**
  The word [`redact_secrets()`](#ir.secret_scan.redact_secrets) leaves in place of a secret

### ir.secret_scan.SECRET_PATTERNS *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Pattern](https://docs.python.org/3/library/re.html#re.Pattern)]* *= {'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(?=[A-Za-z_-]{0,64}\\\\d)(?!(?=[a-z0-9_-]{32,300}(?![A-Za-z0-9_-]))(?=(?:[a-z0-9_-]{0,100}?(?<![a-z0-9])[a-z]{3,}(?![a-z0-9])){3})(?![a-z0-9_-]{0,300}?(?<![a-z0-9])(?=[a-z0-9]{7})(?=), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20,}'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\\\\.eyJ[A-Za-z0-9_-]{10,}\\\\.[A-Za-z0-9_-]{10,}'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(?=[A-Za-z]{0,35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(?=[^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40,76}[ \\\\t]\*\\\\r?\\\\n){3,}(?:[ \\\\t>#]\*[A-Za-z0-9+/]{2,76}={0,2}[ \\\\t]\*\\\\r?(?:\\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/=]{16,}(?:(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20,}'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20,}'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24,}'), 'url-credentials': re.compile('(?<=://)[^\\\\s/:@\\\\[\\\\]]{1,128}:(?!(?:(?i:pass(?:word|wd)?|secret|changeme|example|your[-_]?(?:password|pass|secret|key|token)|x{3,})|\\\\\*{3,}|\\\\.{3,}|<[A-Za-z_][A-Za-z0-9_-]{0,63}>|\\\\{[A-Za-z_][A-Za-z)}*

`kind -> pattern`. Extend by passing your own mapping as `patterns=`.

### ir.secret_scan.mask_random_strings(text)

`text` with each long random string replaced by the start of its hash.

A string joined to a word is masked too, when 32 letters and digits or more of it
stand without a separator. Not masked: a joined token whose own `-`, `_`, `+` or
`/` leaves no 32 in a row (one is enough in a token of 40 characters; about half of
the base64 ones), which reads as a path; when 32 do stand in a row, only they are
masked, and the rest of the token stays. Masked without need: a file id of 44
characters, a hash glued to letters, or a long name with a digit and no separator.

```pycon
>>> mask_random_strings("a plain title")
'a plain title'
>>> mask_random_strings("notes/" + "Zk3vQ9tLw8XbR2mN" + "c7YpJ5sHd4GfUa1E" + ".md")
'notes/[random string, sha1 7e394d90].md'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.secret_scan.redact_location(text)

[`redact_secrets()`](#ir.secret_scan.redact_secrets) for a path or a link: only formats a location can hold.

The part before any `?` or `#` is a path, which cannot hold a key-shaped slug or a
PEM body; a query string or fragment can carry a real key, and gets every pattern.

```pycon
>>> redact_location("docs/sk-learn-pipeline-1-2-3-a-very-long-slug-indeed/readme.md")
'docs/sk-learn-pipeline-1-2-3-a-very-long-slug-indeed/readme.md'
>>> redact_location("https://bob:" + "hunter" + "2@example.org/x")
'https://[redacted url-credentials]@example.org/x'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.secret_scan.redact_secrets(text, \*, patterns={'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(? = [A-Za-z_-]{0, 64}\\\\d)(?!(?=[a-z0-9_-]{32, 300}(?![A-Za-z0-9_-]))(?=(?:[a-z0-9_-]{0, 100}?(?<![a-z0-9])[a-z]{3, }(?![a-z0-9])){3})(?![a-z0-9_-]{0, 300}?(?<![a-z0-9])(?=[a-z0-9]{7})(?=), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36, }|github_pat_[A-Za-z0-9_]{60, })'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20, }'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10, }\\\\.eyJ[A-Za-z0-9_-]{10, }\\\\.[A-Za-z0-9_-]{10, }'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(? = [A-Za-z]{0, 35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(? = [^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40, 76}[ \\\\t]\*\\\\r?\\\\n){3, }(?: [ \\\\t>#]\*[A-Za-z0-9+/]{2, 76}={0, 2}[ \\\\t]\*\\\\r?(?: \\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/ = ]{16, }(?: (?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50, }'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20, }'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20, }'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24, }'), 'url-credentials': re.compile('(?< = ://)[^\\\\s/:@\\\\[\\\\]]{1, 128}: (?!(?:(?i:pass(?:word|wd)?|secret|changeme|example|your[-_]?(?:password|pass|secret|key|token)|x{3, })|\\\\\*{3, }|\\\\.{3, }|<[A-Za-z_][A-Za-z0-9_-]{0, 63}>|\\\\{[A-Za-z_][A-Za-z)})

`text` with each secret replaced by `[redacted <kind>]`.

```pycon
>>> redact_secrets("use AKIA" + "A" * 16 + " here")
'use [redacted aws-access-key] here'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.secret_scan.redact_values(value, redact, `*`, by_key=None)

`redact` applied to every string inside `value` (keys included).

A string held under a key of `by_key` goes through that key’s own redactor
instead (see [`LOCATION_REDACTORS`](#ir.secret_scan.LOCATION_REDACTORS)). Sets become lists, as they would when stored.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ir.secret_scan.secret_kinds(text, \*, patterns={'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(? = [A-Za-z_-]{0, 64}\\\\d)(?!(?=[a-z0-9_-]{32, 300}(?![A-Za-z0-9_-]))(?=(?:[a-z0-9_-]{0, 100}?(?<![a-z0-9])[a-z]{3, }(?![a-z0-9])){3})(?![a-z0-9_-]{0, 300}?(?<![a-z0-9])(?=[a-z0-9]{7})(?=), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36, }|github_pat_[A-Za-z0-9_]{60, })'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20, }'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10, }\\\\.eyJ[A-Za-z0-9_-]{10, }\\\\.[A-Za-z0-9_-]{10, }'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(? = [A-Za-z]{0, 35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(? = [^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40, 76}[ \\\\t]\*\\\\r?\\\\n){3, }(?: [ \\\\t>#]\*[A-Za-z0-9+/]{2, 76}={0, 2}[ \\\\t]\*\\\\r?(?: \\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/ = ]{16, }(?: (?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50, }'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20, }'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20, }'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24, }'), 'url-credentials': re.compile('(?< = ://)[^\\\\s/:@\\\\[\\\\]]{1, 128}: (?!(?:(?i:pass(?:word|wd)?|secret|changeme|example|your[-_]?(?:password|pass|secret|key|token)|x{3, })|\\\\\*{3, }|\\\\.{3, }|<[A-Za-z_][A-Za-z0-9_-]{0, 63}>|\\\\{[A-Za-z_][A-Za-z)})

The kinds of secret found in `text` (never the secrets themselves).

```pycon
>>> secret_kinds("key = AKIA" + "A" * 16), secret_kinds("nothing here")
(['aws-access-key'], [])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.secret_scan.suspect_kinds(text)

What in `text` may be a secret that [`SECRET_PATTERNS`](#ir.secret_scan.SECRET_PATTERNS) does not name.

Broad on purpose, so it reports things that are no secret; for an audit a person
reads ([`ir.audit.audit_corpus()`](ir.audit.html.md#ir.audit.audit_corpus)), never for redacting. What a known pattern
finds is left out. The kinds: `named-value` (a value with a digit, given to
something called a password, token, secret or key), `random-string` (a long run of
high entropy; a hash is not one) and `key-line` (a full base64 line on its own).
A password made of letters only is not seen: it reads as any other word. Nor is one
made of digits only after a word and `pass:` (`db pass: <digits>`), which reads as
`second pass: 1000000 rows`, or after `passed`, `passing` or `passenger`, or
given to a `pass` in the shape of a decimal, a date or a time. Nor is any after a
`pass` joined to a word (`DBPASS`), which could be `bypass` or `compass`.

Nor are these seen: a value under 6 characters; what follows `secrets:`,
`tokens:` or `api_keys:` (often names or counts); a list under any name, or a
mapping whose keys are not password-like names (`credentials:` then `bob: <x>`);
and a random string joined by `/`, `-`, `_` or `=` to a lower-case word of
three letters or more (`notes/<token>.md`, `session=<token>`), or, when it has no
capitals, to anything (`a1-<token>`), which is how links and file names are made.
[`mask_random_strings()`](#ir.secret_scan.mask_random_strings) does mask most of those. A long random string of its own
is seen wherever it stands, under `secrets:` or in a list as well.

```pycon
>>> suspect_kinds("db password: " + "hunter" + "2x")
['named-value']
>>> suspect_kinds("password: ${DB_PASSWORD}, token = config.token, max_tokens=4096")
[]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
