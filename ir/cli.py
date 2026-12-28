"""Command-line surface for ``ir`` (dispatched by cw).

Commands operate on **named** corpora from the registry (see
:mod:`ir.registry`)::

    ir build skills                 # build/update the skills preset corpus
    ir search skills "deploy app"   # rank candidates (retrieval only)
    ir discover skills "deploy app" # retrieve -> commit to a high-precision subset
    ir discover skills "deploy app" --disclose   # + load each selected item's body
    ir ls                           # list corpora + record counts
    ir coverage reports             # disk-vs-index coverage (silent-gap detector)
    ir info packages                # config + stats for a corpus
    ir maintain --all               # run due background work (idempotent)
    ir schedule                     # install/inspect the OS job that runs it
    ir register notes files --root ~/notes --pattern '.*\\.md$'
    ir rm notes                     # unregister (keeps built data)
    ir eval-gen skills skills_eval.jsonl --k 5        # generate cases (needs aix/LLM)
    ir eval skills skills_eval.jsonl --mode hybrid    # score retrieval on a case file
    ir eval-select skills skills_eval.jsonl           # score the selection stage
    ir sweep-select skills skills_eval.jsonl          # tune max_k/rel for the selector
    ir calibrate-min-score skills skills_eval.jsonl --persist  # abstention floor
    ir discover skills "deploy app" --min-score auto  # use the calibrated floor
    ir synonyms acmecorp            # a term's aliases + a grep regex, from the ledger
    ir synonyms-add "acmecorp, acme corp" --note "client nickname"
    ir search session_turns "acmecorp invoice" -m lexical --expand
    ir find "spaced repetition flashcards"          # scoped federated search + query log
    ir find "audio tagging" --scope repos,packages --json
    ir feedback q-1a2b3c4d5e --wanted owner/repo    # that search missed: say what was wanted
    ir misses --since 7d                            # failed searches, reformulations, feedback
    ir improve --apply                              # turn those misses into fixes, measured
    ir eval find shipped                            # score `ir find` on a find case file
"""

from __future__ import annotations


import functools
import sys

from . import registry
from .embed import EmbedderError
from .eval import DFLT_CALIB_SENSITIVITY_WEIGHT
from .index import build_registered, open_corpus
from .rerank import weights_tag
from .sources import check_front_matter_keys
from .text_files import describe_incomplete, describe_left_out, describe_skipped


def _printable(report: str) -> str:
    """``report`` with what the output cannot encode escaped: a file name must not stop it."""
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    return report.encode(encoding, "backslashreplace").decode(encoding)


def _empty_corpus_msg(name) -> str:
    """The shared 'corpus is empty, build it first' guard message."""
    return f"corpus {name!r} is empty; build it first: ir build {name}"


def _open_ready(name):
    """Open corpus *name*; a never-built *preset* is built once, on first use.

    Presets are auto-registered by :func:`registry.source_for`, so an empty one
    means "nobody ran ``ir build`` on this machine", not "nothing to find".
    Answering "empty" there made callers silently fall back to grep; building
    (seconds with the default embedder) and saying so does not. Non-preset
    corpora are left alone: their source is the user's to choose.
    """
    corpus = open_corpus(name)
    if len(corpus) == 0 and name in registry.PRESETS:
        print(
            f"ir: preset corpus {name!r} was never built; building it now.",
            file=sys.stderr,
        )
        build(name)
        corpus = open_corpus(name)
    return corpus


def _drift_warning(drift, name) -> str:
    """A warning suffix when cases reference gold ids absent from the corpus.

    Returns ``""`` when there is no drift, so call sites can ``out +=`` it
    unconditionally.
    """
    if not drift:
        return ""
    return (
        f"\n  WARNING: {len(drift)} case(s) reference gold ids absent from "
        f"corpus {name!r} (stale fixture?); their misses are not real."
    )


def _report_embedder_errors(func):
    """Turn an :class:`~ir.embed.EmbedderError` into its actionable message.

    An agent cannot tell "no component found" from "broken index" behind a
    traceback; the message (what is wrong + the command that fixes it) is the
    command's output instead.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except EmbedderError as error:
            # stderr + nonzero exit: a failed index is not an empty result, and
            # `&&` chains / agents must not read it as success.
            print(
                f"ir: error (broken index, not an empty result): {error}",
                file=sys.stderr,
            )
            raise SystemExit(2) from error

    return wrapper


def ls():
    """List registered corpora with their kind, embedder, and record count."""
    entries = registry.registered()
    if not entries:
        return "No corpora registered. Try: ir build skills"
    lines = []
    for name, e in entries.items():
        try:
            count = len(open_corpus(name))
        except Exception:
            count = 0
        lines.append(
            f"{name:18} {e['kind']:10} {e.get('embedder', 'default'):10} records={count}"
        )
    return "\n".join(lines)


def register(
    name,
    kind,
    *,
    root=None,
    pattern=None,
    records=None,
    metadata_keys=None,
    id_key=None,
    text_key=None,
    embedder="default",
    reindex_on=None,
    every_hours=None,
    synopsis=False,
    extra_roots=None,
    repos=None,
    allow_private=False,
    visibility=None,
    exclude_nested_repos=False,
):
    """Register a named corpus. kind: skills | packages | reports | files | records | issues.

    A ``records`` corpus is one a package owns: ``--records module:attr`` names the
    callable yielding its record mappings (e.g. ``--records annals.records:records``),
    ``--metadata-keys a,b`` the record fields kept as filterable metadata, and
    ``--id-key`` / ``--text-key`` the fields holding the id and the text (defaults
    ``id`` / ``text``).

    For a ``files`` corpus the same two flags read the front matter of the files (the
    fields between two ``---`` lines): ``--metadata-keys "tags,description=about,url=https://example.org/{name}"``
    keeps a field, a renamed one and one put into a pattern (which cannot hold a comma
    here); ``--id-key name`` is the field that names a file (default: its path).
    ``--exclude-nested-repos`` leaves out the git repositories and worktrees inside the
    folder; each run says how many.

    An ``issues`` corpus holds the issues of GitHub repositories, named with ``--repos
    acme/app,acme/tool``, and which of them block or are part of which. Its builds ask
    GitHub with the ``gh`` command. ``--allow-private`` lets it hold those of private repositories:
    without it, a build stops at one, also when it was public before.

    ``--extra-roots dir1,dir2`` (kind ``reports``) also indexes the reports in
    those folders, outside the repos' docs/ trees.

    Background-work policy (optional; smart per-kind defaults otherwise — see
    `ir.policy`): reindex_on (source-change | interval | manual), every_hours (for
    interval), synopsis (enable LLM synopses, run only in the policy's downtime
    window by `ir maintain`).

    ``--visibility relay`` (owner | relay | public) is the widest audience the corpus is
    for, which `ir find --audience` goes by (see `ir visibility`).
    """
    params = {}
    if root:
        params["root"] = root
    if pattern:
        params["pattern"] = pattern
    if kind == "records" and not records:
        raise ValueError(
            "kind 'records' needs --records module:attr (the callable yielding "
            "the record mappings)."
        )
    if records:
        if kind != "records":
            raise ValueError("--records applies to kind 'records' only.")
        params["fetcher"] = records
    if kind == "issues" and not repos:
        raise ValueError(
            "kind 'issues' needs --repos owner/name (several with commas)."
        )
    if repos:
        if kind != "issues":
            raise ValueError("--repos applies to kind 'issues' only.")
        names = repos.split(",") if isinstance(repos, str) else list(repos)
        params["repos"] = [r.strip() for r in names if r.strip()]
    if allow_private:
        if kind != "issues":
            raise ValueError("--allow-private applies to kind 'issues' only.")
        params["allow_private"] = True
    if (metadata_keys or id_key) and kind not in ("records", "files"):
        raise ValueError(
            "--metadata-keys and --id-key apply to kinds 'records' and 'files' only."
        )
    if metadata_keys:
        keys = (
            metadata_keys.split(",")
            if isinstance(metadata_keys, str)
            else list(metadata_keys)
        )
        params["metadata_keys"] = [k.strip() for k in keys if k.strip()]
        if kind == "files":
            check_front_matter_keys(params["metadata_keys"])
    if id_key:
        params["id_key"] = id_key
    if exclude_nested_repos:
        if kind != "files":
            raise ValueError("--exclude-nested-repos applies to kind 'files' only.")
        params["exclude_nested_repos"] = True
    if text_key:
        if kind != "records":
            raise ValueError("--text-key applies to kind 'records' only.")
        params["text_key"] = text_key
    if extra_roots:
        if kind != "reports":
            raise ValueError("--extra-roots applies to kind 'reports' only.")
        roots = (
            extra_roots.split(",")
            if isinstance(extra_roots, str)
            else list(extra_roots)
        )
        params["extra_roots"] = [r.strip() for r in roots if r.strip()]
    maintenance = None
    if reindex_on or every_hours or synopsis:
        reindex = {}
        if every_hours:
            reindex = {"on": "interval", "every_hours": float(every_hours)}
        elif reindex_on:
            reindex = {"on": reindex_on}
        maintenance = {"reindex": reindex, "synopsis": {"enabled": bool(synopsis)}}
    registry.register(
        name,
        kind,
        embedder=embedder,
        maintenance=maintenance,
        visibility=visibility,
        **params,
    )
    return f"registered {name!r} (kind={kind}, embedder={embedder})"


def visibility(name=None, level=None):
    """Show who each corpus is for, or label corpus NAME: owner | relay | public.

    ``owner``: its owner only (what an unlabelled corpus is). ``relay``: also an assistant
    that may pass on what it finds. ``public``: anyone. `ir find --audience relay` then
    searches only what is open to that audience. A scope's ``visibility`` in scopes.toml
    counts too, and the strictest holds. A corpus with a label of its own that is
    registered with another definition becomes its owner's: build it, then label it.
    One that awaits a build of its definition is its owner's until then, and marked so,
    with the files that no build can open it without, if there are any.
    """
    from .scopes import load_scopes
    from .visibility import visibility_of

    try:
        scopes = load_scopes().values()  # an error there, before a label is written
        if level is not None:
            registry.set_visibility(name, level)
        known = {*registry.registered(), *registry.built_presets()}
    except (KeyError, ValueError, RuntimeError) as error:
        raise SystemExit(f"ir visibility: {error.args[0]}") from None
    if name and name not in known:
        raise SystemExit(f"ir visibility: no corpus is registered or built as {name!r}")
    names = [name] if name else sorted(known)
    entries = registry.registered()

    def line(name):
        entry = entries.get(name)
        waits = entry is not None and registry.awaits_build(name, entry)
        files = registry.closed_by(name, entry) if waits else []
        unread = f"{', '.join(files)} readable or gone, then " if files else ""
        note = f"  (first: {unread}ir build {name})" if waits else ""
        return f"{visibility_of(name, scopes=scopes):<8}{name}{note}"

    return _printable("\n".join(map(line, names)))


def build(name, *, embedder=None, full=True):
    """Build or incrementally update a registered (or preset) corpus.

    With synopses on in its policy, this has the LLM write the missing ones, at any hour.
    """
    corpus = build_registered(name, embedder=embedder, full=full)
    out = f"built {name!r}: {len(corpus)} records (embedder {corpus.embedder_id})"
    if corpus.left_out:
        out += f"; {describe_left_out(corpus.left_out)}"
    if corpus.skipped:
        out = _printable(f"{out}\n{describe_skipped(corpus.skipped)}")
    if corpus.incomplete:
        out = _printable(f"{out}\n{describe_incomplete(corpus.incomplete)}")
    return out


@_report_embedder_errors
def search(
    name,
    query,
    *,
    k=10,
    mode="dense",
    fusion=None,
    rerank=None,
    rerank_text="surface",
    expand=False,
    filter=None,
    variant_weight=1.0,
    lexical="bm25",
    prefix=False,
    audience=None,
):
    """Search a built corpus and print the top-k hits.

    mode: dense (cosine) | lexical (BM25) | hybrid (dense + BM25 fused). fusion
    (hybrid only): rrf (rank-based, default unless the corpus sets its own) | blend
    (magnitude-preserving; better abstention separability — see ir_08).
    ``--rerank cross-encoder`` adds the cross-encoder precision stage (needs the
    ``ir[rerank]`` extra; without it the search warns and keeps the first-stage ranking); ``--rerank-text``
    picks what it reads: surface (default) | artifact. Reranked scores are on the
    reranker's own scale. ``--expand`` also searches the query's variants from the
    synonym ledger (``ir synonyms``) and fuses them (best score per artifact across
    the variants; the original query is always one of them; ``--variant-weight 0.5``
    demotes the variants against the query itself, to keep the original on top; 0
    keeps variant-only hits at the tail; a ``--rerank`` stage replaces the weighted scores). ``--filter`` is a
    JSON metadata filter in the Mongo-style form of ``ir.search(filter=...)``,
    e.g. ``--filter '{"project": "dol"}'`` or ``'{"source": {"$in": ["a", "b"]}}'``;
    operators: $eq $ne $in $nin $gt $gte $lt $lte $exists, plus $and/$or/$not.
    ``--lexical fts5`` ranks the lexical leg (mode lexical / hybrid) with the persisted
    SQLite FTS5 index (Porter-stemmed; scores on its own scale) instead of in-memory
    BM25; ``--prefix`` then also matches the last query word as a prefix.
    ``--audience relay`` (or ``public``) refuses a corpus not open to those who will see
    the result (see `ir visibility`), and ``--mode grep``, which reads files as they are now.
    """
    _check_open("search", audience, name, mode=mode)
    corpus = _open_ready(name)
    if len(corpus) == 0:
        return _empty_corpus_msg(name)
    lines = []
    hits = corpus.search(
        query,
        k=k,
        mode=mode,
        fusion=fusion,  # None: the corpus's own default (or rrf) decides
        **_rerank_kw(rerank, rerank_text),
        **_expand_kw(expand, name, variant_weight),
        **_filter_kw(filter),
        **_lexical_kw(lexical, prefix),
        **_shown_kw(audience),
    )
    for h in hits:
        # artifact_id is the unique label across corpora (skill name[@parent],
        # package name, or a report's relative path).
        lines.append(f"{h.score:+.3f}  {h.artifact_id}  [{h.surface_kind}]")
    return "\n".join(lines) or "(no matches)"


def _check_open(verb, audience, corpora, *, mode=None):
    """End the command if ``audience`` may not see one of ``corpora``, before opening any."""
    from .visibility import opened_to

    try:
        opened_to(audience, corpora, mode=mode)
    except (LookupError, ValueError) as error:
        raise SystemExit(f"ir {verb}: {error}") from None


def _shown_kw(audience):
    """The ``search`` kwarg that keeps what is excluded from others than the owner."""
    from .visibility import shown_to

    doc_filter = shown_to(audience)
    return {} if doc_filter is None else {"doc_filter": doc_filter}


def _lexical_kw(lexical="bm25", prefix=False):
    """Search kwargs for the lexical backend; empty (today's behavior) for the default."""
    kw = {}
    if lexical != "bm25":
        kw["lexical"] = lexical
    if prefix:
        kw["lexical_options"] = {"prefix": True}
    return kw


def _expand_kw(expand, name, variant_weight=1.0):
    """Search kwargs for ledger-based query expansion; empty (today's behavior) when off.

    ``variant_weight`` (below 1.0) demotes the expansion variants against the query
    itself; it needs ``--expand`` (without a formulator there are no variants).
    """
    import math

    if not (math.isfinite(variant_weight) and 0 <= variant_weight <= 1):
        raise SystemExit("--variant-weight must be a number in [0, 1]")
    if not expand:
        if variant_weight != 1.0:
            raise SystemExit("--variant-weight needs --expand (no variants otherwise)")
        return {}
    from .synonyms import make_synonym_formulator

    kw = {"formulate": make_synonym_formulator(corpus=name)}
    if variant_weight != 1.0:
        kw["variant_weight"] = float(variant_weight)
    return kw


def _filter_kw(filter):
    """Search kwargs for a JSON metadata filter; empty (today's behavior) when unset."""
    if filter is None or not str(filter).strip():
        return {}
    import json

    try:
        parsed = json.loads(filter) if isinstance(filter, str) else filter
    except json.JSONDecodeError as e:
        raise SystemExit(
            f'--filter must be a JSON object, e.g. \'{{"k": "v"}}\': {e}'
        ) from None
    if not isinstance(parsed, dict):
        raise SystemExit("--filter must be a JSON object (a Mongo-style filter)")
    if not parsed:
        return {}
    from vd.base import UnsupportedFilterError
    from vd.filters import validate_filter

    try:
        validate_filter(parsed)
    except (UnsupportedFilterError, AttributeError, TypeError, ValueError) as e:
        # vd raises a bare AttributeError for a malformed $and/$or operand
        raise SystemExit(f"--filter: unusable filter ({e})") from None
    return {"filter": parsed}


def _rerank_kw(rerank, rerank_text):
    """Search kwargs for an optional rerank stage; empty (today's behavior) when off."""
    if not rerank:
        return {}
    return {"rerank": rerank, "rerank_text": rerank_text or "surface"}


@_report_embedder_errors
def discover(
    name,
    query,
    *,
    k=10,
    mode="hybrid",
    strategy="conservative",
    disclose=False,
    min_score=None,
    fusion=None,
    rerank=None,
    rerank_text="surface",
    expand=False,
    filter=None,
    variant_weight=1.0,
    lexical="bm25",
    prefix=False,
    log=False,
    audience=None,
):
    """Search a corpus, commit to a distractor-robust subset, and show it.

    Retrieves ``k`` candidates, then *selects* the few high-precision results an
    agent should act on (or abstains). ``--disclose`` additionally loads each
    selected item's body (SKILL.md / file text) via its stored pointer.
    ``--min-score auto`` turns on absolute abstention using the floor calibrated
    by ``ir calibrate-min-score`` (or pass a float). mode: dense | lexical |
    hybrid. fusion (hybrid only): rrf (default) | blend (magnitude-preserving;
    pair with --min-score for abstention — see ir_08). strategy: conservative |
    top_k | rel_threshold | score_gap. ``--rerank cross-encoder`` adds the
    calibrated cross-encoder precision stage (``--rerank-text`` picks what it
    reads); with ``--min-score auto`` it uses the floor calibrated under the same
    ``--rerank`` / ``--rerank-text``. ``--expand`` adds the query's variants from
    the synonym ledger (``ir synonyms``). ``--filter`` takes the JSON form of the
    metadata filter (see ``search``). ``--lexical fts5`` / ``--prefix``: see ``search``
    (``--min-score auto`` is refused with it: the floors are calibrated on BM25 scores).
    ``--log`` writes the search to the query log (``ir misses`` reads it), as ``ir find``
    always does. ``--audience``: see ``search``.
    """
    import time

    from .select import discover as _discover

    started = time.perf_counter()
    _check_open("discover", audience, name, mode=mode)
    corpus = _open_ready(name)
    if len(corpus) == 0:
        return _empty_corpus_msg(name)
    floor = (
        "auto"
        if min_score == "auto"
        else (None if min_score is None else float(min_score))
    )
    result = _discover(
        corpus,
        query,
        k=k,
        mode=mode,
        strategy=strategy,
        disclose_level="body" if disclose else "metadata",
        min_score=floor,
        # unset: the corpus's own default (or rrf) decides, as it does for ir.discover
        **({"fusion": fusion} if fusion else {}),
        **_rerank_kw(rerank, rerank_text),
        **_expand_kw(expand, name, variant_weight),
        **_filter_kw(filter),
        **_lexical_kw(lexical, prefix),
        audience=audience,
    )
    if log:
        _log_discover(
            name, query, result, k=k, mode=mode, started=started, audience=audience
        )
    if result.abstained:
        return (
            f"(abstained: {result.reason}; {result.n_retrieved} candidates retrieved)"
        )
    lines = [
        f"selected {len(result.results)}/{result.n_retrieved} "
        f"({result.strategy} / {result.mode}, {result.reason}):"
    ]
    for d in result.results:
        lines.append(f"  {d.score:+.3f}  {d.name}")
        if disclose and d.body:
            preview = d.body.strip().replace("\n", " ")[:160]
            lines.append(f"           {preview}…")
    return "\n".join(lines)


def _log_discover(name, query, result, *, k, mode, started, audience=None):
    """One query-log record for an opted-in ``ir discover`` (kind ``discover``).

    A log that cannot be written warns on stderr; the search result stands.
    """
    import time

    from .querylog import default_log, log_find

    outcome = (
        "hits" if result.results else ("abstained" if result.n_retrieved else "zero")
    )
    try:
        log_find(
            default_log(),
            kind="discover",
            query=query,
            hits=[
                {"source": d.source or name, "id": d.artifact_id, "score": d.score}
                for d in result.results
            ],
            outcome=outcome,
            corpora=[name],
            k=k,
            mode=mode,
            latency_ms=(time.perf_counter() - started) * 1000,
            **({"audience": audience} if audience else {}),
        )
    except Exception as error:  # bookkeeping never costs the answer
        print(
            f"ir: query not logged ({type(error).__name__}: {error})", file=sys.stderr
        )


def find(
    query,
    *,
    scope=None,
    k=8,
    caller=None,
    session=None,
    mode=None,
    budget=None,
    audience=None,
    json=False,
):
    """Find QUERY among your things: scoped, federated search, logged for improvement.

    ``--scope repos,packages`` picks named scopes (``all``: every scope); without it,
    the configured default scopes (``~/.config/ir/scopes.toml``; shipped: repos,
    packages, skills; ``research`` and ``sessions`` on request). A scope not built on this machine is skipped
    and named, never an error. A package and its GitHub repository come back as one
    result. Prints one line per result (kind, ids, description, then link and local
    path) and the query id; ``--json`` prints the same as JSON (id, ids, kind, title,
    link, local_path, source, score per hit). ``--caller`` names who asked (default
    ``$IR_CALLER`` or ``cli``); ``--session`` the session (default ``$IR_SESSION`` or
    Claude Code's). ``--mode`` forces dense | lexical | hybrid for every corpus (default:
    each scope's own mode, else hybrid). ``--budget 10`` is how many seconds to wait
    for each scope (default: the scope's, else 30; 0: no limit); a scope over budget is
    named, not waited on. ``--audience relay`` (or ``public``) leaves out every corpus not
    open to those who will see the result (see `ir visibility`). Hits under ``~/.config/ir/exclude`` are never shown. Report a miss with ``ir feedback QUERY_ID``.
    ``(weak)`` marks a result found only in corpora whose best match is under their
    calibrated floor (``ir calibrate-min-score``); all weak: perhaps nothing fits. The
    corpora that could not be judged are named (``--json``: ``all_weak``, ``strength``).
    A failed search exits 1, after printing its result (with ``--json``, as JSON).
    """
    import json as _json

    from .find import find as _find

    try:
        result = _find(
            query,
            scope=scope,
            k=int(k),
            caller=caller,
            session=session,
            mode=mode,
            budget_s=None if budget is None else float(budget),
            audience=audience,
        )
    except (ValueError, RuntimeError) as error:  # a bad scope or scopes config
        if json:
            print(_json.dumps({"outcome": "error", "error": str(error), "hits": []}))
        raise SystemExit(f"ir find: {error}") from None
    out = (
        _json.dumps(result.to_dict(), indent=2, ensure_ascii=False)
        if json
        else str(result)
    )
    if result.outcome == "error":
        print(out)
        raise SystemExit(1)
    return out


def neighbors(
    name,
    *,
    types=None,
    depth=1,
    limit=50,
    corpora=None,
    refresh=False,
    json=False,
    page=None,
    audience=None,
):
    """Show what NAME links to and what links to it, with the line each link is on.

    NAME is an id (``reports:my_repo/docs/x.md``, or without the corpus), a file path, an
    issue (``owner/repo#12`` or its URL) or a title. Read from what the indexed things
    say: Markdown and wiki links, GitHub issues, Supersedes / Amends lines, skill
    mentions, package dependencies. ``--types supersedes,mentions`` keeps those types;
    ``--depth 2`` adds the neighbours' neighbours; ``--limit`` is how many to show.
    ``--corpora reports,skills`` reads only those (default: every built one). The first
    call after a build takes a few seconds; ``--refresh`` reads the files again.
    ``--json`` prints a nodes-and-links document. ``--page links.html`` writes a web page
    to look around from NAME instead, over the file if there is one: the 500 nearest items
    at most two links away (``--types``, ``--depth``, ``--limit`` and ``--json`` do not
    apply to it). ``--audience relay`` (or ``public``) reads only the corpora open to those
    who will see the result (see `ir visibility`).
    """
    import json as _json
    from pathlib import Path

    from .links import describe, link_graph
    from .scopes import split_names

    try:
        graph = link_graph(
            split_names(corpora) or None, refresh=refresh, audience=audience
        )
        if page:
            from .links_page import page as page_of

            text = page_of(focus=name, graph=graph)
            Path(page).expanduser().write_text(text, encoding="utf-8")
            return f"wrote {page}"
        around = graph.ego(
            name,
            depth=int(depth),
            types=split_names(types) or None,
            limit=int(limit),
        )
    except (LookupError, ValueError) as error:
        if audience is None and not isinstance(error, LookupError):
            raise
        raise SystemExit(f"ir neighbors: {error.args[0]}") from None
    except OSError as error:
        if not page:
            raise
        raise SystemExit(f"ir neighbors: the page was not written: {error}") from None
    if json:
        return _json.dumps(around, indent=2, ensure_ascii=False)
    return describe(around)


def related(
    query,
    *,
    k=10,
    seeds=5,
    scope=None,
    types=None,
    caller=None,
    json=False,
    audience=None,
):
    """What is linked to what QUERY finds: the search picks the start, the links go on.

    Runs ``ir find`` for the first ``--seeds`` hits, then ranks what their links reach
    (see `ir neighbors`), nearest and best connected first, each with the links that lead
    to it. For "what is related", "what replaced this", "what else touches it"; for a plain
    lookup use ``ir find``, whose results this does not change. ``--scope`` is where the
    search looks (as in ``ir find``; the links go anywhere); ``--types supersedes,amends``
    follows those links only. ``--audience relay`` (or ``public``) searches, and follows
    links into, only the corpora open to those who will see the result (see `ir
    visibility`); without it the links go to every built corpus. ``--json`` prints a
    nodes-and-links document. The search is logged like any other. Exits 1 when it fails.
    """
    import json as _json
    from functools import partial

    from .find import find as _find
    from .related import describe_related
    from .related import related as _related
    from .scopes import split_names

    try:
        document = _related(
            query,
            k=int(k),
            seeds=int(seeds),
            types=split_names(types) or None,
            find=partial(_find, scope=scope, caller=caller, verb="related"),
            audience=audience,
        )
    except (ValueError, RuntimeError) as error:  # a bad scope or scopes config
        raise SystemExit(f"ir related: {error}") from None
    out = (
        _json.dumps(document, indent=2, ensure_ascii=False)
        if json
        else describe_related(document)
    )
    if document["outcome"] == "error":
        print(out)
        raise SystemExit(1)
    return out


def feedback(query_id, *, wanted=None, wrong=None, found_elsewhere=None, caller=None):
    """Record that search QUERY_ID missed: what was wanted, what was wrong, where it was.

    ``--wanted ID[,ID]``: what should have come back (an id as ``ir find`` prints it);
    ``--wrong ID[,ID]``: what came back and is not it; ``--found-elsewhere TEXT``: where
    it was found in the end. ``ir misses`` reports these with their searches.
    """
    from .querylog import default_log, log_feedback
    from .scopes import split_names

    try:
        rec = log_feedback(
            default_log(),
            query_id,
            wanted=split_names(wanted),
            wrong=split_names(wrong),
            found_elsewhere=found_elsewhere,
            caller=caller,
        )
    except (LookupError, ValueError) as error:
        raise SystemExit(f"ir feedback: {error.args[0]}") from None
    return f"recorded feedback on {rec['query_id']}"


def misses(*, since="7d", window="5m", json=False):
    """Report the searches that missed: failed, reformulated, or flagged with feedback.

    ``--since 7d`` (s, m, h, d, w) bounds the report; ``--window 5m`` is how close two
    searches by one caller must be to count as a reformulation chain. Reads the query
    log that ``ir find`` (and ``ir discover --log``) write; ``--json`` for tools.
    """
    from .querylog import misses as _misses

    try:
        report = _misses(since=since, window=window)
    except ValueError as error:
        raise SystemExit(f"ir misses: {error}") from None
    if json:
        import json as _json

        return _json.dumps(report.to_dict(), indent=2, ensure_ascii=False, default=str)
    return str(report)


def improve(*, since="7d", apply=False, mode=None, desk=False, json=False):
    """Turn logged search misses into fixes: ledger entries, find cases, proposals.

    Replays each miss of the last ``--since`` (``ir misses``) with ``ir find`` and
    classifies it: fixed, ranked_low, stale_alias, index_gap, or unjudged (nobody said
    what was wanted). For ranked_low it tries synonym-ledger entries and keeps one only
    if the miss ranks higher and MRR and recall@10 on ``ir eval find local`` do not
    drop; each judged miss becomes a find case. Index gaps and stale aliases are
    written as proposals to ``<data dir>/improve_proposals.jsonl``; ``--desk`` submits
    them to the equerry desk instead (only on the desk's writer of record). Re-tests
    older ledger entries first and appends one metrics row per run. Dry run by
    default: ``--apply`` writes, holding the maintenance lock so no ``ir maintain``
    rebuilds a corpus mid-run. ``--mode`` forces one ranking mode (default: each
    scope's).
    """
    from .improve import improve as _improve

    propose = None
    if desk:
        from .improve import equerry_proposer

        try:
            propose = equerry_proposer()
        except ImportError:
            raise SystemExit("ir improve --desk: equerry is not installed") from None
    try:
        if apply:
            from .maintenance import MaintenanceBusy, single_run

            try:
                with single_run():
                    report = _improve(
                        since=since, apply=True, mode=mode, propose=propose
                    )
            except MaintenanceBusy as busy:
                raise SystemExit(f"ir improve: {busy}") from None
        else:
            report = _improve(since=since, apply=False, mode=mode, propose=propose)
    except ValueError as error:
        raise SystemExit(f"ir improve: {error}") from None
    if json:
        import json as _json

        return _json.dumps(report.to_dict(), indent=2, ensure_ascii=False, default=str)
    return str(report)


def coverage(name="reports"):
    """Report disk-vs-index coverage for a reports or packages corpus (silent-gap detector).

    Independently walks every ``*/*/docs`` and ``*/*/misc/docs`` tree on disk and
    diffs the includable reports against what is actually indexed, listing any
    file that is on disk but missing from the index (rebuild with ``ir build`` to
    fix). Catches the ingestion gaps that back-translation evals structurally
    cannot — a doc that was never indexed can never be an eval gold id.
    """
    from .coverage import packages_coverage, reports_coverage

    corpus = open_corpus(name)
    if len(corpus) == 0:
        return _empty_corpus_msg(name)
    kind = (registry.get(name) or {}).get("kind", name)
    diff = packages_coverage if kind == "packages" else reports_coverage
    return str(diff(name))


def audit(name=None, *, depth=2):
    """Show what a corpus holds (every registered one without a name).

    Artifacts by folder, those under a folder the exclude file names, and those
    whose indexed text holds a secret-shaped string (what was found is not printed).
    --depth is the number of folder levels shown.
    """
    from .audit import audit_corpus

    names = [name] if name else sorted(registry.registered())
    return "\n\n".join(str(audit_corpus(n, depth=int(depth))) for n in names)


def info(name):
    """Show a corpus's stored config, stats, policy, and any abstention floors."""
    corpus = open_corpus(name)
    cfg = corpus.store.get_config()
    reg = registry.get(name)
    calibrated = corpus.store.calibration_modes()
    floors = {}
    for m in calibrated:
        rec = corpus.store.get_calibration(m)
        weights = (
            rec.get("surface_weights")
            if weights_tag(rec.get("surface_weights"))
            else None
        )
        # a weighted floor's key is a tag; say which weights it is for
        label = f"{m} (surface_weights={weights})" if weights else m
        floors[label] = rec.get("min_score")
    cal = f"\nmin_score floors: {floors}" if floors else ""
    pol = registry.policy_for(name)
    state = corpus.store.get_maintenance_state()
    last = state.get("last_maintained", "never")
    syn = pol.synopsis
    syn_str = f"enabled, scope={syn.scope}/{syn.window_days}d" if syn.enabled else "off"
    window = f", downtime={syn.downtime_hours}" if syn.downtime_hours else ""
    policy_str = (
        f"\npolicy: reindex={pol.reindex.on}"
        + (f"/{pol.reindex.every_hours}h" if pol.reindex.every_hours else "")
        + f", synopsis={syn_str}{window}\nlast maintained: {last}"
    )
    return (
        f"name: {name}\nregistered: {reg}\nrecords: {len(corpus)}\n"
        f"config: {cfg}{policy_str}{cal}"
    )


def _heartbeat(line):
    """Timestamped, flushed progress line: a long run leaves a trail in the job log."""
    from datetime import datetime

    print(
        f"[{datetime.now().isoformat(timespec='seconds')}] maintain {line}", flush=True
    )


def maintain(name=None, *, all=False, dry_run=False):
    """Run due background work: incremental reindex, synopsis in its downtime window.

    With a name, maintains that corpus; with --all (or no name), every registered
    corpus. Idempotent and safe to schedule (cron/launchd): it no-ops what is not
    due. A file that cannot be read is named and skipped, and the run still succeeds; when
    most files of a corpus cannot be, that corpus failed. --dry-run reports what would run
    without doing it.
    """
    from .maintenance import MaintenanceBusy, maintain as _maintain, single_run

    try:
        if dry_run:
            results = _maintain(name=name, all=all, dry_run=True)
        else:
            # Overlapping runs can interleave writes to one corpus store; the
            # scheduled job and a manual run both arrive through here.
            with single_run():
                results = _maintain(name=name, all=all, progress=_heartbeat)
    except MaintenanceBusy as busy:
        return f"skipped: {busy}"
    if not results:
        return "no corpora registered"
    out = _printable("\n".join(str(r) for r in results))
    failures = [r for r in results if r.error]
    if failures:
        # The report goes to stdout even when the run failed -- `ir maintain --all
        # > report.txt` must not lose the corpora that succeeded just because one
        # did not. Only the summary rides SystemExit, whose job here is the
        # non-zero exit code: a sweep that half-fails and exits 0 is
        # indistinguishable from a healthy one, which is how corpora go stale
        # unnoticed. `ir schedule --status` reads that exit code back.
        print(out)
        raise SystemExit(
            f"{len(failures)} of {len(results)} corpora failed to maintain."
        )
    return out


def schedule(
    *,
    every=None,
    status=False,
    restart=False,
    remove=False,
    dry_run=False,
    backend=None,
    asked_by=None,
    quote=None,
):
    """Install, inspect, and operate the job that runs ``ir maintain``.

    Bare ``ir schedule`` is idempotent: it creates the schedule when there is
    none, and when there already is one it reports it (interval, definition,
    whether the OS has it loaded, last run) plus how to operate it, rather than
    silently reinstalling over a schedule you tuned.

    An existing definition's environment is carried forward by every operation,
    so operating a working schedule from a shell that happens to lack $PP never
    silently re-points it at a different corpus store.

    every: interval as 15m / 2h / 1d, or a plain number of minutes.
    status: report only; never mutates.
    restart: reload the definition and re-pin it to this interpreter.
    remove: stop the schedule and delete its definition.
    dry_run: print the definition that would be written, and write nothing.
    backend: whenthen | launchd | cron (default: whenthen when it is installed, else whichever this machine provides).
    asked_by: whenthen: who asked (a session or tool name).
    quote: whenthen: the request, in the words it was made.
    """
    from . import schedule as _schedule

    # Mutually exclusive: silently letting one flag win would make
    # `--restart --every 15m` report success while ignoring the interval.
    chosen = [
        flag
        for flag, on in (
            ("--status", status),
            ("--restart", restart),
            ("--remove", remove),
            ("--dry-run", dry_run),
        )
        if on
    ]
    if len(chosen) > 1:
        return f"ir schedule: {' and '.join(chosen)} cannot be combined"
    if every is not None and (restart or remove or status):
        return f"ir schedule: --every cannot be combined with {chosen[0]}"

    try:
        if status:
            state = _schedule.status(backend=backend)
        elif remove:
            state = _schedule.remove(backend=backend)
        elif restart:
            state = _schedule.restart(backend=backend, source=asked_by, quote=quote)
        elif dry_run:
            state = _schedule.install(
                every=every, backend=backend, dry_run=True, source=asked_by, quote=quote
            )
        else:
            state = _schedule.ensure(
                every=every, backend=backend, source=asked_by, quote=quote
            )
    except _schedule.ScheduleError as error:
        return f"ir schedule: {error}"
    except OSError as error:
        # The whole point of this command is to report on the machine's
        # scheduler; an unreadable definition or a vanished directory has to read
        # as a message, not a traceback.
        return f"ir schedule: {error}"
    return _schedule.render(state)


def rm(name):
    """Unregister a corpus (does not delete its built data)."""
    registry.unregister(name)
    return f"unregistered {name!r}"


@_report_embedder_errors
def eval(name, cases, *, mode="hybrid", k=10):
    """Score a built corpus's retrieval against a DiscoveryCase JSONL file.

    cases: path to a JSONL file of cases (see :mod:`ir.eval`); each line is a
    ``{"query": ..., "gold": [artifact_id, ...]}`` record (empty ``gold`` = an
    abstention case). Prints recall@k / NDCG@k / MRR / MAP plus the failure-mode
    taxonomy. mode: dense | lexical | hybrid.

    NAME ``find`` scores the ``ir find`` pipeline instead: each case line is
    ``{"query", "gold": [ids in order], "scope"?: "repos,packages"}``, and CASES may be
    ``shipped`` (ir's public examples) or ``local`` (``<data dir>/find_cases.jsonl``).
    Prints MRR, recall@1 and recall@k, and each case's first gold rank.
    """
    from .eval import evaluate_discovery, load_cases, validate_cases

    if name == "find":
        from .find import cases_path, evaluate_find

        path = cases_path(cases)
        if not path.is_file():
            return f"no find case file at {str(path)!r}"
        return str(evaluate_find(path, k=int(k), mode=mode))

    corpus = open_corpus(name)
    if len(corpus) == 0:
        return _empty_corpus_msg(name)
    case_list = load_cases(cases)
    if not case_list:
        return f"no cases found in {cases!r}"
    drift = validate_cases(corpus, case_list)
    report = evaluate_discovery(
        corpus, case_list, mode=mode, primary_k=k, k_values=tuple(sorted({1, 5, k}))
    )
    out = str(report)
    out += _drift_warning(drift, name)
    return out


def eval_gen(name, out, *, k=5, abstention_frac=0.15, max_artifacts=None):
    """Generate an eval-case file for a corpus by back-translation (needs aix/LLM).

    Writes a DiscoveryCase JSONL set (gold cases + an abstention slice) for the
    registered corpus *name* to *out*, stamping a corpus-signature into the
    header so the frozen file can be checked against the live corpus later. This
    command calls an LLM via aix; scoring it afterwards (`ir eval`) is offline.
    """
    from .eval import save_cases
    from .eval_gen import build_eval_set, corpus_signature

    source = registry.source_for(name)
    kwargs = {}
    if max_artifacts is not None:
        kwargs["max_artifacts"] = int(max_artifacts)
    cases = build_eval_set(
        source, k=k, abstention_frac=abstention_frac, corpus_name=name, **kwargs
    )
    save_cases(
        cases,
        out,
        meta={"corpus": name, "corpus_signature": corpus_signature(source), "k": k},
    )
    n_gold = sum(not c.gold_is_none for c in cases)
    return (
        f"wrote {len(cases)} cases ({n_gold} gold, {len(cases) - n_gold} abstention) "
        f"to {out!r}"
    )


@_report_embedder_errors
def eval_select(
    name,
    cases,
    *,
    strategy="conservative",
    mode="hybrid",
    k=10,
    max_k=3,
    rel=0.9,
    min_score=None,
):
    """Score a selector against a DiscoveryCase JSONL file (selection quality).

    Reports the conditional commit rate (the selection decision isolated from
    retrieval) plus selection precision / recall / F1 and abstention accuracy.
    strategy: conservative | top_k | rel_threshold | score_gap. mode: dense |
    lexical | hybrid. max_k / rel / min_score tune the commit (see `ir.select`);
    `ir sweep-select` sweeps them to find good values.
    """
    from .eval import evaluate_selection, load_cases, validate_cases

    corpus = open_corpus(name)
    if len(corpus) == 0:
        return _empty_corpus_msg(name)
    case_list = load_cases(cases)
    if not case_list:
        return f"no cases found in {cases!r}"
    drift = validate_cases(corpus, case_list)
    report = evaluate_selection(
        corpus,
        case_list,
        strategy=strategy,
        mode=mode,
        k=k,
        max_k=int(max_k),
        rel=float(rel),
        min_score=None if min_score is None else float(min_score),
    )
    out = str(report)
    out += _drift_warning(drift, name)
    return out


@_report_embedder_errors
def sweep_select(
    name,
    cases,
    *,
    strategy="conservative",
    mode="hybrid",
    k=10,
    objective="selection_f1",
):
    """Sweep selector knobs (max_k × rel) against a case file; print the grid + best.

    Retrieves once per case and reuses the candidates across the whole grid, so
    the sweep is cheap. Prints a table (one row per setting, best objective first)
    and the winning max_k / rel. Use it to pick `ir.select` defaults empirically.
    objective: selection_f1 | selection_precision | selection_recall |
    conditional_commit_rate | mean_selected_size. mode: dense | lexical | hybrid.
    """
    from .eval import load_cases, sweep_selector, validate_cases

    corpus = open_corpus(name)
    if len(corpus) == 0:
        return _empty_corpus_msg(name)
    case_list = load_cases(cases)
    if not case_list:
        return f"no cases found in {cases!r}"
    drift = validate_cases(corpus, case_list)
    sweep = sweep_selector(
        corpus, case_list, strategy=strategy, mode=mode, k=k, objective=objective
    )
    out = str(sweep)
    out += _drift_warning(drift, name)
    return out


@_report_embedder_errors
def calibrate_min_score(
    name,
    cases,
    *,
    mode="hybrid",
    k=10,
    sensitivity_weight=DFLT_CALIB_SENSITIVITY_WEIGHT,
    persist=False,
    fusion=None,
    rerank=None,
    rerank_text="surface",
):
    """Calibrate the absolute abstention min_score floor for a corpus + mode.

    Separates in-scope (gold-bearing) from out-of-scope (empty-gold) query top
    scores and reports the floor that best splits them, with sensitivity /
    specificity / Youden's J. ``cases`` must include BOTH gold-bearing and
    abstention cases — generate them with ``ir eval-gen`` (it adds an abstention
    slice). ``--persist`` stores the floor so ``ir discover ... --min-score auto``
    will abstain by it. ``--sensitivity-weight`` (0..1, balanced default);
    lower it to abstain more readily (precision-leaning). For hybrid, calibrate
    with ``--fusion blend`` (rank-based RRF barely separates — see ir_08) and
    query under the same fusion. mode: dense | lexical | hybrid. fusion (hybrid
    only): rrf | blend. ``--rerank cross-encoder`` calibrates the floor for a
    reranked search (its own floor, stored apart from the plain one); query with
    the same ``--rerank`` / ``--rerank-text``.
    """
    from .eval import calibrate_min_score as _calibrate
    from .eval import load_cases, validate_cases

    corpus = open_corpus(name)
    if len(corpus) == 0:
        return _empty_corpus_msg(name)
    case_list = load_cases(cases)
    if not case_list:
        return f"no cases found in {cases!r}"
    drift = validate_cases(corpus, case_list)
    calib = _calibrate(
        corpus,
        case_list,
        mode=mode,
        k=int(k),
        sensitivity_weight=float(sensitivity_weight),
        persist=bool(persist),
        **({"fusion": fusion} if fusion else {}),
        **_rerank_kw(rerank, rerank_text),
    )
    out = str(calib)
    if persist and calib.min_score is not None:
        fusion_hint = (
            f" --fusion {calib.fusion}"
            if mode == "hybrid" and calib.fusion not in (None, "rrf")
            else ""
        ) + (f" --rerank {rerank}" if rerank else "")
        out += (
            f"\n  persisted → ir discover {name} ... --mode {mode}{fusion_hint} "
            f"--min-score auto"
        )
    if calib.min_score is None:
        out += (
            f"\n  NOTE: no floor calibrated ({calib.reason}); a floor needs both "
            f"gold-bearing and abstention cases. Add abstention cases via ir eval-gen."
        )
    out += _drift_warning(drift, name)
    return out


def synonyms(term=None, *, corpus=None):
    """Show what the synonym ledger knows: a term's aliases and grep regex, or all entries.

    The ledger (``$IR_SYNONYMS`` or ``<config dir>/synonyms.jsonl``) holds a corpus's
    private vocabulary (nicknames, renamed packages, jargon) learned from misses. Use
    the printed regex in ``rg`` / ``astern grep``; ``ir search --expand`` uses the
    same entries. Add with ``ir synonyms-add``.
    """
    from .synonyms import aliases, ledger_path, load_synonyms, term_regex

    entries = load_synonyms(corpus=corpus)
    if term is None:
        lines = [f"# {ledger_path()} ({len(entries)} entries)"]
        for e in entries:
            arrow = " -> " if e.oneway else " = "
            scope = f"  [{e.corpus}]" if e.corpus else ""
            note = f"  # {e.note}" if e.note else ""
            lines.append(arrow.join(e.terms) + scope + note)
        return "\n".join(lines)
    terms = aliases(term, entries)
    return f"aliases: {', '.join(terms)}\nregex:   {term_regex(terms)}"


def synonyms_add(
    terms, *, note="", oneway=False, corpus=None, miss_query=None, found=None
):
    """Record corpus vocabulary in the synonym ledger: comma-separated equivalent terms.

    ``ir synonyms-add "acmecorp, acme corp, ac" --note "client nickname"``. Add only
    after a verified find that the word made possible; ``--oneway`` makes the first
    term expand to the others but not back; ``--corpus`` scopes the entry.
    ``--miss-query "the query that missed" --found "id1,id2"`` records the miss and
    what the word found, so the entry can later be replayed through ``ir.eval``
    (``ir.synonyms_eval.replay_ledger``) and demoted if it does not help.
    """
    from .synonyms import add_synonyms, ledger_path

    provenance = None
    if miss_query or found:
        if not (miss_query and found):
            raise SystemExit("--miss-query and --found go together")
        provenance = {
            "miss_query": miss_query,
            "found_ids": [i.strip() for i in str(found).split(",") if i.strip()],
            **({"corpus": corpus} if corpus else {}),
        }
    e = add_synonyms(
        [t for t in str(terms).split(",")],
        note=note,
        oneway=oneway,
        corpus=corpus,
        provenance=provenance,
    )
    return f"added to {ledger_path()}: {e.to_json()}"


@_report_embedder_errors
def synonyms_replay(name, *, apply=False, mode="lexical"):
    """Replay the synonym ledger's entries against corpus NAME and say which still help.

    Each entry recorded with ``--miss-query`` / ``--found`` is searched with and without
    its expansion through ``ir.eval``: ``helps``, ``no_effect``, ``hurts`` or
    ``unverifiable`` (no provenance, its ids are not in this corpus, or vd missing).
    Dry run by default; ``--apply`` bumps ``verified`` on a win and demotes a ``hurts``
    (or a ``no_effect`` that never won). Demoted entries stay in the file but stop
    expanding searches.
    """
    from .synonyms import update_entries
    from .synonyms_eval import apply_verdicts, replay_ledger

    corpus = _open_ready(name)
    verdicts = replay_ledger(corpus, mode=mode)
    if not verdicts:
        return f"(no ledger entries for {name!r})"
    lines = []
    for v in verdicts:
        scores = (
            f"  ndcg {v.without:.3f} -> {v.with_entry:.3f}"
            if v.without is not None
            else ""
        )
        lines.append(f"{v.verdict:<12}{' = '.join(v.entry.terms)}{scores}")
    changes = apply_verdicts(verdicts)
    if apply:
        lines.append(f"{update_entries(changes)} ledger line(s) updated")
    else:
        lines.append(f"{len(changes)} ledger line(s) would change (use --apply)")
    return "\n".join(lines)


def word_index(name, *, drop=False):
    """Keep corpus NAME's word index on disk, so a lexical search answers at once.

    For a corpus of many thousand records: without it, every new process reads them all
    before its first lexical search (minutes for a few hundred thousand), and ``ir find``
    reports the scope as not searched. Built once here, then brought up to date at the end
    of each build. Takes disk: about twice the corpus's text. ``--drop`` deletes it
    and goes back to indexing in memory. See :func:`ir.keep_word_index`.
    """
    from .index import keep_word_index

    done = keep_word_index(name, keep=not drop)
    if drop:
        return f"{name!r}: the word index is deleted"
    counts = ", ".join(f"{n} {what}" for what, n in done.items() if n) or "no change"
    return f"{name!r}: the word index is kept on disk ({counts})"


COMMANDS = [
    ls,
    register,
    visibility,
    build,
    word_index,
    search,
    discover,
    coverage,
    audit,
    info,
    maintain,
    schedule,
    rm,
    eval,
    eval_gen,
    eval_select,
    sweep_select,
    calibrate_min_score,
    synonyms,
    synonyms_add,
    synonyms_replay,
    find,
    neighbors,
    related,
    feedback,
    misses,
    improve,
]
