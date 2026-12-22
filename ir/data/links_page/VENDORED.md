# What is vendored here

The page of `ir.links_page` is one file that fetches nothing, so the library that draws it is inlined from this folder. It is copied as built, with its licence beside it and in its own first lines, which travel into every page.

| File | From | Version | Licence |
|---|---|---|---|
| `cytoscape.min.js` | [cytoscape](https://github.com/cytoscape/cytoscape.js) `dist/cytoscape.min.js` | 3.35.0 | MIT (`cytoscape.LICENSE`) |

To refresh it: copy the file from a released version, update the table, and run `python -m pytest tests/test_links_page.py`, which checks that the version is the one the file names and that the file can sit inside a `<script>` element.
