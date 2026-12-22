"""Named search scopes: the words a person or an assistant uses instead of corpus names.

``ir find`` asks "find X among my things" without naming corpora. A **scope** maps a
plain word (``repos``, ``packages``, ``research``) to the corpora that answer it. The
mapping is per-install configuration, with defaults shipped here:

    shipped defaults (:data:`DFLT_SCOPES`)  <  ``<config dir>/scopes.toml``

The config file (``~/.config/ir/scopes.toml``, or ``$IR_SCOPES``) adds scopes or
replaces a shipped one wholesale, and may set which scopes a scope-less ``find``
searches::

    default = ["repos", "packages", "research", "skills"]

    [scopes.repos]
    corpora = ["gh_repos"]
    description = "GitHub repositories (ghir)"

    [scopes.notes]
    corpora = ["notes"]
    mode = "lexical"            # optional: this scope's ranking mode (default hybrid)
    budget_s = 10               # optional: seconds to wait for it (default 30; 0: no limit)

``all`` means every *defined* scope (a built corpus that no scope names is not
searched: name it in a scope). A scope whose corpora are not built on this machine is
**skipped and named**, never an error: an install that has no session index still answers ``find`` over the rest. To
add a scope, register a corpus (``ir register notes records --records mod:attr``),
build it, and name it in the config.

>>> scopes = load_scopes(path=None)
>>> scopes["repos"].corpora
('gh_repos',)
>>> resolve_scopes(["packages", "repos"], scopes=scopes)
['packages', 'gh_repos']
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .visibility import validate_audience


#: The scope name that means "every defined scope".
ALL = "all"

#: Ranking modes a scope may name.
_MODES = ("dense", "lexical", "hybrid")


@dataclass(frozen=True)
class Scope:
    """A named set of corpora (``corpora`` in priority order, used for rank ties).

    ``mode`` is the ranking mode for its corpora (``None``: the caller's, else hybrid),
    e.g. ``"lexical"`` for a scope served where no embedding model is installed.
    ``visibility`` is the widest audience its corpora are for (:mod:`ir.visibility`).
    """

    name: str
    corpora: tuple[str, ...]
    description: str = ""
    mode: str | None = None
    budget_s: float | None = None
    visibility: str | None = None


def _scope(
    name: str,
    corpora: Sequence[str],
    description: str = "",
    mode: str | None = None,
    budget_s: float | None = None,
) -> Scope:
    return Scope(name, tuple(corpora), description, mode, budget_s)


#: Shipped scopes. Corpus names are the ones ir's presets and its known record
#: providers register (``gh_repos`` is registered by ``ghir refresh``); a corpus this
#: install has not built is skipped at search time.
DFLT_SCOPES: Mapping[str, Scope] = {
    s.name: s
    for s in (
        _scope("repos", ["gh_repos"], "GitHub repositories, cloned or not (ghir)"),
        _scope("packages", ["packages"], "local packages and repos on disk"),
        # Large text corpora: lexical, so they answer in seconds without a model.
        _scope(
            "research",
            ["reports", "agent_work"],
            "reports and research notes",
            "lexical",
        ),
        _scope("skills", ["skills", "agents"], "agent skills and subagents"),
        _scope("sessions", ["session_synopses"], "past agent sessions", "lexical"),
    )
}

#: The scopes a scope-less ``find`` searches when the config sets no ``default``: the
#: small, fast ones. Research and sessions are large and hold working notes; ask for
#: them by name (``--scope research``).
DFLT_DEFAULT_SCOPES = ("repos", "packages", "skills")


def scopes_path() -> Path:
    """Where the per-install scopes config lives (``$IR_SCOPES`` or ``<config>/scopes.toml``)."""
    env = os.environ.get("IR_SCOPES")
    if env:
        return Path(env).expanduser()
    from .config import config_dir

    return config_dir() / "scopes.toml"


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        import tomllib
    except ImportError:  # Python 3.10
        try:
            import tomli as tomllib
        except ImportError as error:
            raise RuntimeError(
                f"reading {path} needs Python 3.11+ or the `tomli` package "
                f"(pip install tomli)."
            ) from error
    with path.open("rb") as f:
        return tomllib.load(f)


def _parse(config: Mapping[str, Any], *, origin: str) -> dict[str, Scope]:
    """The ``[scopes.*]`` tables of a config mapping, validated."""
    tables = config.get("scopes") or {}
    if not isinstance(tables, Mapping):
        raise ValueError(f"{origin}: 'scopes' must be a table of [scopes.<name>]")
    out = {}
    for name, spec in tables.items():
        if name == ALL:
            raise ValueError(f"{origin}: '{ALL}' is reserved (it means every scope)")
        corpora = spec.get("corpora") if isinstance(spec, Mapping) else None
        if not corpora or isinstance(corpora, str):
            raise ValueError(f'{origin}: [scopes.{name}] needs corpora = ["name", ...]')
        mode = spec.get("mode")
        if mode is not None and mode not in _MODES:
            raise ValueError(f"{origin}: [scopes.{name}] mode must be one of {_MODES}")
        budget = spec.get("budget_s")
        if budget is not None and (
            isinstance(budget, bool) or not isinstance(budget, (int, float))
        ):
            raise ValueError(f"{origin}: [scopes.{name}] budget_s must be a number")
        visibility = spec.get("visibility")
        if visibility is not None:
            validate_audience(visibility, what=f"{origin}: [scopes.{name}] visibility")
        out[name] = Scope(
            name,
            tuple(str(c) for c in corpora),
            spec.get("description", ""),
            mode,
            budget,
            visibility,
        )
    return out


def load_config(path: str | Path | None = ...) -> dict[str, Any]:
    """The raw scopes config (``{}`` when the file is absent; ``path=None`` skips it)."""
    if path is None:
        return {}
    p = scopes_path() if path is ... else Path(path)
    return _read_toml(p) if p.is_file() else {}


def load_scopes(*, path: str | Path | None = ...) -> dict[str, Scope]:
    """Shipped scopes overlaid with the config file's (``path=None``: shipped only)."""
    config = load_config(path)
    origin = str(scopes_path() if path is ... else path)
    return {**DFLT_SCOPES, **_parse(config, origin=origin)}


def default_scope_names(
    *, scopes: Mapping[str, Scope] | None = None, path: str | Path | None = ...
) -> list[str]:
    """The scopes a scope-less ``find`` searches.

    The config's ``default``; else the shipped :data:`DFLT_DEFAULT_SCOPES` that are
    defined; else every scope.
    """
    scopes = load_scopes(path=path) if scopes is None else scopes
    configured = load_config(path).get("default")
    if configured is not None and (
        isinstance(configured, str) or not all(isinstance(c, str) for c in configured)
    ):
        raise ValueError('scopes config: default must be a list, e.g. ["repos"]')
    if configured:
        unknown = sorted(set(configured) - set(scopes))
        if unknown:
            raise ValueError(f"scopes config 'default' names unknown scopes {unknown}")
        return list(configured)
    return [s for s in DFLT_DEFAULT_SCOPES if s in scopes] or list(scopes)


def split_names(names: str | Iterable[str] | None) -> list[str]:
    """``"a, b"`` or ``["a", "b"]`` -> ``["a", "b"]`` (``None`` -> ``[]``).

    >>> split_names("repos, packages")
    ['repos', 'packages']
    """
    if names is None:
        return []
    if isinstance(names, str):
        names = names.split(",")
    return [n.strip() for n in names if n and n.strip()]


def expand_scope_names(
    names: str | Iterable[str] | None,
    *,
    scopes: Mapping[str, Scope],
    default: Sequence[str] | None = None,
) -> list[str]:
    """Scope names with ``all`` expanded and an empty request replaced by ``default``.

    Raises ``ValueError`` on an unknown scope, listing the known ones.
    """
    requested = split_names(names) or list(default if default is not None else scopes)
    out: list[str] = []
    for name in requested:
        for n in scopes if name == ALL else [name]:
            if n not in scopes:
                raise ValueError(
                    f"unknown scope {n!r}; known scopes: {', '.join(scopes)} "
                    f"(or '{ALL}'). Add one in {scopes_path()}."
                )
            if n not in out:
                out.append(n)
    return out


def resolve_scopes(
    names: str | Iterable[str] | None,
    *,
    scopes: Mapping[str, Scope] | None = None,
    default: Sequence[str] | None = None,
) -> list[str]:
    """The corpora of the named scopes, deduplicated, in scope then corpus order."""
    scopes = load_scopes() if scopes is None else scopes
    corpora: list[str] = []
    for n in expand_scope_names(names, scopes=scopes, default=default):
        corpora.extend(c for c in scopes[n].corpora if c not in corpora)
    return corpora


def corpus_kinds(
    scopes: Mapping[str, Scope], scope_names: Sequence[str]
) -> dict[str, str]:
    """``{corpus: scope}``: the first requested scope naming each corpus (its "kind")."""
    kinds: dict[str, str] = {}
    for n in scope_names:
        for c in scopes[n].corpora:
            kinds.setdefault(c, n)
    return kinds
