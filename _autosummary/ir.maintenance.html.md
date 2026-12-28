# ir.maintenance

Idempotent background-work runner — `ir maintain` (issue #58).

The *executing* half of ir’s maintenance story (the declarative half is
[`ir.policy`](ir.policy.html.md#module-ir.policy)). [`maintain()`](#ir.maintenance.maintain) reads each corpus’s resolved
[`MaintenancePolicy`](ir.policy.html.md#ir.policy.MaintenancePolicy) and does the work that is **due**:

- an **incremental rebuild** when reindex is due (`source-change` is always
  due — the build is a near-no-op when nothing changed; `interval` only when
  stale; `manual` never);
- when `synopsis.enabled`, the rebuild gives new / changed artifacts an LLM synopsis
  ([`ir.policy.with_policy_synopsis()`](ir.policy.html.md#ir.policy.with_policy_synopsis), as any build of the registered corpus does) —
  and because that build may call an LLM, it is run **only inside the policy’s
  downtime window**.

It is safe to call as often as a scheduler likes: it no-ops when nothing is due,
and records `last_maintained` so interval policies converge. ir runs the work;
*scheduling* it is external — a cron / launchd entry calls `ir maintain --all`
every N minutes, and the downtime window lives in the policy (data), not in ir.

[`ir.schedule`](ir.schedule.html.md#module-ir.schedule) installs that entry for you (`ir schedule`) and reports on it;
it writes a definition and exits, so the executor is still cron / launchd:

```default
# what `ir schedule --every 15m` writes on a cron machine:
*/15 * * * *  <python> -m ir maintain --all >> ~/.cache/ir/maintain.log 2>&1
```

Because a scheduled run has nobody watching it, [`maintain()`](#ir.maintenance.maintain) is fault-isolated
per corpus: one corpus failing is recorded on its own result and the sweep carries
on, rather than aborting and leaving the corpora after it silently unmaintained.
Within a corpus of files, one that cannot be read is skipped and named on the result;
that is not a failure, unless most of them cannot be.

### Module Attributes

| [`DFLT_STALE_LOCK_AFTER`](#ir.maintenance.DFLT_STALE_LOCK_AFTER)   | A lock older than this is assumed to belong to a run that was killed rather than one still working.                                          |
|--------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_STUCK_INTERVALS`](#ir.maintenance.DFLT_STUCK_INTERVALS)    | A run holding the lock for more than this many scheduled intervals is reported as possibly stuck (an hourly job should not run for 3 hours). |

### Functions

| [`lock_path`](#ir.maintenance.lock_path)()                                       | Where the single-run lock lives (regenerable, so the cache dir).                                      |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| [`maintain`](#ir.maintenance.maintain)([name, all, now, dry_run, progress])     | Run due background work for one corpus (*name*) or every registered one (*all*).                      |
| [`maintain_corpus`](#ir.maintenance.maintain_corpus)(name, \*[, now, dry_run, full])   | Do the due background work for one corpus (idempotent).                                               |
| [`single_run`](#ir.maintenance.single_run)(\*[, path, stale_after])               | Hold the maintenance lock, or raise [`MaintenanceBusy`](#ir.maintenance.MaintenanceBusy). |
| [`stuck_run_problem`](#ir.maintenance.stuck_run_problem)(every_minutes, \*[, path, ...]) | A warning if a live maintenance run has outlived *stuck_intervals* intervals.                         |

### Classes

| [`MaintenanceResult`](#ir.maintenance.MaintenanceResult)(name, ran, reason[, ...])   | What [`maintain_corpus()`](#ir.maintenance.maintain_corpus) did (or would do) for one corpus.   |
|------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|

### Exceptions

| [`MaintenanceBusy`](#ir.maintenance.MaintenanceBusy)   | Another maintenance run holds the lock.   |
|--------------------------------------------------------------------|-------------------------------------------|

### ir.maintenance.DFLT_STALE_LOCK_AFTER *= datetime.timedelta(seconds=21600)*

A lock older than this is assumed to belong to a run that was killed rather
than one still working. Generous, because a first full build of a large corpus
legitimately takes a long time and reclaiming a *live* lock is the bad outcome.

### ir.maintenance.DFLT_STUCK_INTERVALS *= 3*

A run holding the lock for more than this many scheduled intervals is
reported as possibly stuck (an hourly job should not run for 3 hours).

### *exception* ir.maintenance.MaintenanceBusy

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Another maintenance run holds the lock.

### *class* ir.maintenance.MaintenanceResult(name, ran, reason, reindex=False, synopsis=False, records=None, error=None, skipped=dict(), left_out=(), incomplete=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What [`maintain_corpus()`](#ir.maintenance.maintain_corpus) did (or would do) for one corpus.

#### incomplete *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

`{artifact: reason}` of the synopses that could not be written.

#### left_out *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]* *= ()*

The nested git repositories that the corpus is told to leave out.

#### skipped *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

`{name: reason}` of the files that could not be read; the rest is indexed.

### ir.maintenance.lock_path()

Where the single-run lock lives (regenerable, so the cache dir).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.maintenance.maintain(name=None, `*`, all=False, now=None, dry_run=False, progress=None)

Run due background work for one corpus (*name*) or every registered one (*all*).

With neither, defaults to all registered corpora. Returns one
[`MaintenanceResult`](#ir.maintenance.MaintenanceResult) per corpus considered.

**A named corpus raises; a sweep records.** Asking for one corpus by name is a
direct request, and swallowing its error would turn a typo’d name into a
result that reads as success to any caller written before `error` existed.
A sweep is the unattended case, where the opposite is true: one corpus
failing must not leave every corpus after it stale with nothing to say so.

*progress*, when given, is called with a heartbeat line as each corpus starts
and finishes, so a long run leaves a trail in the scheduled job’s log.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`MaintenanceResult`](#ir.maintenance.MaintenanceResult)]

### ir.maintenance.maintain_corpus(name, `*`, now=None, dry_run=False, full=True)

Do the due background work for one corpus (idempotent).

Reads the corpus’s resolved policy and its `last_maintained` time, decides
whether a (synopsis-aware) reindex is due *and* permitted now, and — unless
`dry_run` — runs the incremental build and records the run.

* **Return type:**
  [`MaintenanceResult`](#ir.maintenance.MaintenanceResult)

### ir.maintenance.single_run(`*`, path=None, stale_after=None)

Hold the maintenance lock, or raise [`MaintenanceBusy`](#ir.maintenance.MaintenanceBusy).

Two maintenance runs on one corpus store are not safe: the packed store
rewrites `matrix`/`ids`/`metas` as separate files, so interleaved
writers can leave a matrix whose rows no longer line up with its ids — an
index that answers confidently and wrongly, with nothing raised. launchd
already runs one instance per label, but that does not cover cron (which
happily stacks runs) or the manual `ir maintain --all` this tool’s own
menu suggests while the agent may be mid-run.

A lock whose owning process is gone, or which is older than *stale_after*, is
reclaimed — a killed run must not wedge maintenance forever.

### ir.maintenance.stuck_run_problem(every_minutes, `*`, path=None, now=None, stuck_intervals=3)

A warning if a live maintenance run has outlived *stuck_intervals* intervals.

Reads the single-run lock (pid + start time); `None` when there is no lock,
its holder is gone, the interval is unknown, or the run is within bounds.
Read-only: it never kills or reclaims anything.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)
