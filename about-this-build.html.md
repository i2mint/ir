# About this build

This documentation was built on **2026-12-22 01:44 UTC** from commit 1dcc6b1 on branch master, for **ir 0.1.132** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.132) is behind the latest release on PyPI (0.1.133): `pip install ir` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 1dcc6b13cf1bbfcb78efe67d2ddae89c092b1399 |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 50947058772                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 1dcc6b13cf1bbfcb78efe67d2ddae89c092b1399 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.26  |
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

Latest release: 0.1.133, newer than the documented version (0.1.132).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout 1dcc6b13cf1bbfcb78efe67d2ddae89c092b1399
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
