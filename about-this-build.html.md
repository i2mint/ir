# About this build

This documentation was built on **2026-12-22 00:52 UTC** from commit fda3c8b on branch master, for **ir 0.1.128** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.128) is behind the latest release on PyPI (0.1.129): `pip install ir` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | fda3c8b56b24e0ad121d6d20ded3ce0403bf072e |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 50938818449                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | fda3c8b56b24e0ad121d6d20ded3ce0403bf072e (in the history of the built commit) |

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

Latest release: 0.1.129, newer than the documented version (0.1.128).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout fda3c8b56b24e0ad121d6d20ded3ce0403bf072e
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
