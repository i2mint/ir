# About this build

This documentation was built on **2026-12-24 09:14 UTC** from commit e6f85af on branch master, for **ir 0.1.149** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.149) is behind the latest release on PyPI (0.1.150): `pip install ir` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | e6f85af2f0ce1750907d5d1e16f73b8e715aa8e9 |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 51552793848                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | e6f85af2f0ce1750907d5d1e16f73b8e715aa8e9 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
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

Latest release: 0.1.150, newer than the documented version (0.1.149).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout e6f85af2f0ce1750907d5d1e16f73b8e715aa8e9
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
