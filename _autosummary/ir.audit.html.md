# ir.audit

What each corpus holds: which folders, and what should not be in it.

A search can put anything indexed in front of an assistant, which may pass it on.
[`audit_corpus()`](#ir.audit.audit_corpus) lets the owner see the reach of a corpus: artifacts per folder,
artifacts under a folder the exclude file names (indexed before it was listed), and
artifacts whose indexed text holds something shaped like a secret. The build redacts
the known formats with the same patterns, so finding none of those says little: a second,
broader detector ([`suspect_kinds()`](ir.secret_scan.html.md#ir.secret_scan.suspect_kinds)) lists what a person should look at.

### Module Attributes

| [`DFLT_DEPTH`](#ir.audit.DFLT_DEPTH)         | `<letter>/<repo>` under the projects folder.                        |
|---------------------------------------------------------------------|---------------------------------------------------------------------|
| [`MAX_SHOWN_SUSPECTS`](#ir.audit.MAX_SHOWN_SUSPECTS) | Suspects printed per corpus; `AuditReport.suspects` holds them all. |
| [`NO_PATH`](#ir.audit.NO_PATH)            | Label of artifacts that record no local file.                       |

### Functions

| [`audit_corpus`](#ir.audit.audit_corpus)(name, \*[, depth, ...])   | Audit the built corpus `name`.   |
|-----------------------------------------------------------------------------------------|----------------------------------|

### Classes

| [`AuditReport`](#ir.audit.AuditReport)(name[, built, artifacts, ...])   | One corpus: artifact counts by folder, and the artifacts to look at.   |
|-----------------------------------------------------------------------------------------------|------------------------------------------------------------------------|

### *class* ir.audit.AuditReport(name, built=True, artifacts=0, folders=dict(), excluded=list(), secrets=dict(), suspects=dict(), ids=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One corpus: artifact counts by folder, and the artifacts to look at.

`excluded`, `secrets` and `suspects` name an artifact by a label fit to print:
its id, with what looks like a secret masked, and a hash when two labels are the
same. `ids` gives the id behind each label. It may hold a secret, so neither
`str` nor `repr` shows it; `dataclasses.asdict` does.

### ir.audit.DFLT_DEPTH *= 2*

`<letter>/<repo>` under the projects folder.

* **Type:**
  Folder levels shown

### ir.audit.MAX_SHOWN_SUSPECTS *= 20*

Suspects printed per corpus; `AuditReport.suspects` holds them all.

### ir.audit.NO_PATH *= '(no local path)'*

Label of artifacts that record no local file.

### ir.audit.audit_corpus(name, \*, depth=2, projects_root=None, patterns=None, open_corpus=<function open_built_corpus>, scan=<function secret_kinds>, suspect=<function suspect_kinds>)

Audit the built corpus `name`. Reads every record; writes nothing.

`scan` names the secrets of known formats; `suspect` the broader finds for a
person to look at (`None` skips them). `suspect` is not given the paths and
links of a record’s metadata, whose slugs and ids look random. In the ids and folders
of the report (`scan` is given each of those too), what a rule takes for a secret
is masked; `AuditReport.ids` leads from a masked id back to the real one.

* **Return type:**
  [`AuditReport`](#ir.audit.AuditReport)
