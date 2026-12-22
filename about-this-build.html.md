# About this build

This documentation was built on **2026-12-22 16:30 UTC** from commit 8b17bc1 on branch master, for **ir 0.1.141** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 8b17bc1d0d283bd9773c5c7484b9a2c8847a805f |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 51108426385                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 8b17bc1d0d283bd9773c5c7484b9a2c8847a805f (in the history of the built commit) |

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

Latest release: 0.1.141, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout 8b17bc1d0d283bd9773c5c7484b9a2c8847a805f
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
