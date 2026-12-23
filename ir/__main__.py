"""``python -m ir`` / ``ir`` CLI entry point (cw dispatch)."""

from __future__ import annotations

import dataclasses
import io
import sys

import cw

from .cli import COMMANDS

#: ir's grammar takes ordinary parameters positionally (``ir build NAME``,
#: ``ir search NAME QUERY``) and exposes keyword-only parameters as options.
#: That is ``BY_NAME_IF_KWONLY``, and it is load-bearing rather than decorative:
#: under cw's ARGH default (``BY_NAME_IF_HAS_DEFAULT``) the two commands with a
#: defaulted *positional* parameter change grammar -- ``ir maintain [name]``
#: becomes ``ir maintain --name NAME`` and ``ir coverage [name]`` likewise.
#: ``tests/test_cli_surface.py`` pins that difference so this line cannot be
#: dropped silently.
CONVENTION = dataclasses.replace(cw.ARGH, naming=cw.BY_NAME_IF_KWONLY)


#: ``--filter`` and ``--fusion`` share a first letter, and cw (like argh) then drops
#: *both* short flags. ``-f`` has always meant ``--fusion``, so it is pinned back.
#: Likewise ``discover``'s ``--log`` would take ``-l`` away from ``--lexical``.
SHORT_FLAGS = {
    cmd: {"fusion": {"flags": ["-f", "--fusion"]}} for cmd in ("search", "discover")
}
SHORT_FLAGS["discover"]["lexical"] = {"flags": ["-l", "--lexical"]}


def mk_parser():
    """Build ir's argument parser (a plain :class:`argparse.ArgumentParser`)."""
    return cw.mk_parser(COMMANDS, convention=CONVENTION, config=SHORT_FLAGS)


def main():
    """Dispatch the ``ir`` command-line interface; return the exit code."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        # A file name that this output cannot encode must not stop a report.
        sys.stdout.reconfigure(errors="backslashreplace")
    return cw.run(mk_parser())


if __name__ == "__main__":
    raise SystemExit(main())
