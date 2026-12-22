# About this build

This documentation was built on **2026-12-22 16:11 UTC** from commit ca893d0 on branch master, for **ir 0.1.141** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.141) is ahead of the latest release on PyPI (0.1.140): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | ca893d0355c2504a576e290e3132407c1b704c2f |
| Branch              | master                                   |
| Tags at this commit | 0.1.141                                  |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 51104824045                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | 74d494fea65ba7684ab07a941af30a3178d02ee5 (in the history of the built commit) |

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

Latest release: 0.1.140, older than the documented version (0.1.141).

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout ca893d0355c2504a576e290e3132407c1b704c2f
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
