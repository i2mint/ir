# About this build

This documentation was built on **2026-12-22 06:25 UTC** from commit 0b11206 on branch master, for **ir 0.1.136** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.136) is ahead of the latest release on PyPI (0.1.135): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 0b112065f559fb1744e8533f6e1f050498910aeb |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 50989548340                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 0b112065f559fb1744e8533f6e1f050498910aeb (in the history of the built commit) |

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

Latest release: 0.1.135, older than the documented version (0.1.136).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout 0b112065f559fb1744e8533f6e1f050498910aeb
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
