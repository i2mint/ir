# About this build

This documentation was built on **2026-12-28 09:50 UTC** from commit 4cefe36 on branch master, for **ir 0.1.161** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.161) is behind the latest release on PyPI (0.1.162): `pip install ir` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 4cefe362dda76e110b6f310ef14aa757ba0cee44 |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 52269425055                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 4cefe362dda76e110b6f310ef14aa757ba0cee44 (in the history of the built commit) |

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

Latest release: 0.1.162, newer than the documented version (0.1.161).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout 4cefe362dda76e110b6f310ef14aa757ba0cee44
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
