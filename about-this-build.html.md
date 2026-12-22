# About this build

This documentation was built on **2026-12-22 15:06 UTC** from commit 87e2d5a on branch master, for **ir 0.1.138** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.138) is behind the latest release on PyPI (0.1.139): `pip install ir` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 87e2d5ab8096906812eb2fb16cd7b63d4be4b15b |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 51090188649                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 87e2d5ab8096906812eb2fb16cd7b63d4be4b15b (in the history of the built commit) |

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

Latest release: 0.1.139, newer than the documented version (0.1.138).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout 87e2d5ab8096906812eb2fb16cd7b63d4be4b15b
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
