# About this build

This documentation was built on **2026-12-28 08:25 UTC** from commit 9eb2b19 on branch master, for **ir 0.1.158** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.158) is behind the latest release on PyPI (0.1.159): `pip install ir` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 9eb2b19c201d07981c22cc5654ea54de7d795c45 |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 52255895353                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 9eb2b19c201d07981c22cc5654ea54de7d795c45 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.36  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #006e4b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.1.159, newer than the documented version (0.1.158).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout 9eb2b19c201d07981c22cc5654ea54de7d795c45
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
