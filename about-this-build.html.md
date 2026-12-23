# About this build

This documentation was built on **2026-12-23 04:53 UTC** from commit 8d9e918 on branch master, for **ir 0.1.144** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.144) is behind the latest release on PyPI (0.1.145): `pip install ir` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 8d9e918ac0ea02b25ae1e544cbfef267df851f6c |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 51250610063                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 8d9e918ac0ea02b25ae1e544cbfef267df851f6c (in the history of the built commit) |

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

Latest release: 0.1.145, newer than the documented version (0.1.144).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout 8d9e918ac0ea02b25ae1e544cbfef267df851f6c
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
