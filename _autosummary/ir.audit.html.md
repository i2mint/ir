# ir.audit

What each corpus holds: which folders, and what should not be in it.

A search can put anything indexed in front of an assistant, which may pass it on.
[`audit_corpus()`](#ir.audit.audit_corpus) lets the owner see the reach of a corpus: artifacts per folder,
artifacts under a folder the exclude file names (indexed before it was listed), and
artifacts whose indexed text holds something shaped like a secret.

### Module Attributes

| [`DFLT_DEPTH`](#ir.audit.DFLT_DEPTH)   | `<letter>/<repo>` under the projects folder.   |
|---------------------------------------------------------------|------------------------------------------------|
| [`NO_PATH`](#ir.audit.NO_PATH)      | Label of artifacts that record no local file.  |

### Functions

| [`audit_corpus`](#ir.audit.audit_corpus)(name, \*[, depth, ...])   | Audit the built corpus `name`.   |
|-----------------------------------------------------------------------------------------|----------------------------------|

### Classes

| [`AuditReport`](#ir.audit.AuditReport)(name[, built, artifacts, ...])   | One corpus: artifact counts by folder, and the artifacts to look at.   |
|-----------------------------------------------------------------------------------------------|------------------------------------------------------------------------|

### *class* ir.audit.AuditReport(name, built=True, artifacts=0, folders=dict(), excluded=list(), secrets=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One corpus: artifact counts by folder, and the artifacts to look at.

### ir.audit.DFLT_DEPTH *= 2*

`<letter>/<repo>` under the projects folder.

* **Type:**
  Folder levels shown

### ir.audit.NO_PATH *= '(no local path)'*

Label of artifacts that record no local file.

### ir.audit.audit_corpus(name, \*, depth=2, projects_root=None, patterns=None, open_corpus=<function open_built_corpus>, scan=<function secret_kinds>)

Audit the built corpus `name`. Reads every record; writes nothing.

* **Return type:**
  [`AuditReport`](#ir.audit.AuditReport)
