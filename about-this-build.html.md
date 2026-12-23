# About this build

This documentation was built on **2026-12-23 03:46 UTC** from commit 9b28f28 on branch master, for **ir 0.1.143** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.143) is behind the latest release on PyPI (0.1.144): `pip install ir` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 9b28f281c8d7e53327a0fd7f9c1105a18cd68dd7 |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 51240324443                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 9b28f281c8d7e53327a0fd7f9c1105a18cd68dd7 (in the history of the built commit) |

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

Latest release: 0.1.144, newer than the documented version (0.1.143).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout 9b28f281c8d7e53327a0fd7f9c1105a18cd68dd7
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
