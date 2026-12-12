# ir.secret_scan

Find and redact credential-shaped strings in text that is about to be indexed.

Only formats with a recognisable prefix are matched, so ordinary prose, hashes and
identifiers are left alone. This is a floor against a token pasted into a note, not
a guarantee that an index holds no secret: a password in a sentence is not seen.
Text is redacted whole, before it is cut into chunks, so a key or token cannot be
split across chunks.

### Module Attributes

| [`SECRET_PATTERNS`](#ir.secret_scan.SECRET_PATTERNS)   | `kind -> pattern`.   |
|--------------------------------------------------------------------|----------------------|

### Functions

| [`redact_secrets`](#ir.secret_scan.redact_secrets)(text, \*[, patterns])   | `text` with each secret replaced by `[redacted <kind>]`.            |
|-----------------------------------------------------------------------------------------|---------------------------------------------------------------------|
| [`redact_values`](#ir.secret_scan.redact_values)(value, redact)           | `redact` applied to every string inside `value` (keys included).    |
| [`secret_kinds`](#ir.secret_scan.secret_kinds)(text, \*[, patterns])     | The kinds of secret found in `text` (never the secrets themselves). |

### ir.secret_scan.SECRET_PATTERNS *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Pattern](https://docs.python.org/3/library/re.html#re.Pattern)]* *= {'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(?=[A-Za-z_-]{0,64}\\\\d)[A-Za-z0-9_-]{32,}'), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20,}'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\\\\.eyJ[A-Za-z0-9_-]{10,}\\\\.[A-Za-z0-9_-]{10,}'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(?=[A-Za-z]{0,35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(?=[^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40,76}[ \\\\t]\*\\\\r?\\\\n){3,}(?:[ \\\\t>#]\*[A-Za-z0-9+/]{2,76}={0,2}[ \\\\t]\*\\\\r?(?:\\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/=]{16,}(?:(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20,}'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20,}'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24,}'), 'url-credentials': re.compile('(?<=://)[^\\\\s/:@\\\\[\\\\]]{1,128}:[^\\\\s/@\\\\[\\\\]]{1,256}(?=@[A-Za-z0-9._\\\\[-])')}*

`kind -> pattern`. Extend by passing your own mapping as `patterns=`.

### ir.secret_scan.redact_secrets(text, \*, patterns={'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(? = [A-Za-z_-]{0, 64}\\\\d)[A-Za-z0-9_-]{32, }'), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36, }|github_pat_[A-Za-z0-9_]{60, })'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20, }'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10, }\\\\.eyJ[A-Za-z0-9_-]{10, }\\\\.[A-Za-z0-9_-]{10, }'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(? = [A-Za-z]{0, 35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(? = [^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40, 76}[ \\\\t]\*\\\\r?\\\\n){3, }(?: [ \\\\t>#]\*[A-Za-z0-9+/]{2, 76}={0, 2}[ \\\\t]\*\\\\r?(?: \\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/ = ]{16, }(?: (?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50, }'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20, }'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20, }'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24, }'), 'url-credentials': re.compile('(?< = ://)[^\\\\s/:@\\\\[\\\\]]{1, 128}: [^\\\\s/@\\\\[\\\\]]{1, 256}(?=@[A-Za-z0-9._\\\\[-])')})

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

### ir.secret_scan.secret_kinds(text, \*, patterns={'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(? = [A-Za-z_-]{0, 64}\\\\d)[A-Za-z0-9_-]{32, }'), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36, }|github_pat_[A-Za-z0-9_]{60, })'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20, }'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10, }\\\\.eyJ[A-Za-z0-9_-]{10, }\\\\.[A-Za-z0-9_-]{10, }'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(? = [A-Za-z]{0, 35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(? = [^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40, 76}[ \\\\t]\*\\\\r?\\\\n){3, }(?: [ \\\\t>#]\*[A-Za-z0-9+/]{2, 76}={0, 2}[ \\\\t]\*\\\\r?(?: \\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/ = ]{16, }(?: (?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50, }'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20, }'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20, }'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24, }'), 'url-credentials': re.compile('(?< = ://)[^\\\\s/:@\\\\[\\\\]]{1, 128}: [^\\\\s/@\\\\[\\\\]]{1, 256}(?=@[A-Za-z0-9._\\\\[-])')})

The kinds of secret found in `text` (never the secrets themselves).

```pycon
>>> secret_kinds("key = AKIA" + "A" * 16), secret_kinds("nothing here")
(['aws-access-key'], [])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
