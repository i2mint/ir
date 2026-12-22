"""The page of ir.links_page: what it holds, what it never does, and how its script reads the data."""

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

import ir
from ir.links import Link, LinkGraph
from ir.links_page import page, page_data

ASSETS = Path(ir.__file__).parent / "data" / "links_page"


def _node(id_, title=None, **kw):
    node = {"id": id_, "title": title or id_, "kind": "document", "corpus": "n", "path": None}
    return {**node, "indexed": True, "dangling": False, "ambiguous": False, **kw}


def _graph(links, **titles):
    ids = dict.fromkeys(x for link in links for x in (link.src, link.dst))
    return LinkGraph({i: _node(i, titles.get(i)) for i in ids}, links)


@pytest.fixture
def chain():
    """a -> b -> c -> d, and e supersedes b."""
    return _graph(
        [
            Link("a", "b", "mentions", source_file="notes/a.md", source_line=3),
            Link("b", "c", "mentions", source_file="notes/b.md", source_line=1, how="inferred"),
            Link("c", "d", "depends_on"),
            Link("e", "b", "supersedes", source_file="notes/e.md", source_line=9),
        ],
        b="The bread",
    )


class _Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags, self.attrs, self.data, self._in = [], [], {}, None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs += attrs
        self._in = dict(attrs).get("id") or tag

    def handle_data(self, data):
        self.data[self._in] = self.data.get(self._in, "") + data

    def handle_endtag(self, tag):
        self._in = None


def test_it_opens_on_the_item_and_holds_what_is_near(chain):
    held = page_data(chain, focus="The bread", depth=1)
    assert held["focus"] == "b" and {n[0] for n in held["nodes"]} == set("abce")
    ids = [n[0] for n in held["nodes"]]
    links = {(ids[s], ids[t], kind, how) for s, t, kind, how, _, _ in held["links"]}
    assert ("e", "b", "supersedes", "recorded") in links and len(links) == 3
    first = held["links"][0]  # the typed ones first, each with where it was read
    assert first[2] == "supersedes" and held["files"][first[4]] == "notes/e.md" and first[5] == 9


def test_an_item_knows_how_many_of_its_links_were_left_out(chain):
    held = page_data(chain, focus="b", depth=1)
    [degree] = [n[4] for n in held["nodes"] if n[0] == "c"]
    assert degree == 2  # d is not on the page


def test_without_a_focus_it_holds_everything(chain):
    held = page_data(chain)
    assert held["focus"] is None and len(held["nodes"]) == 5 and len(held["links"]) == 4


def test_the_number_of_items_is_bounded():
    hub = _graph([Link("hub", f"n{i}", "mentions") for i in range(40)])
    assert len(page_data(hub, focus="hub", limit=10)["nodes"]) == 11


def test_an_unknown_focus_is_an_error(chain):
    with pytest.raises(LookupError, match="nothing indexed"):
        page(focus="nowhere", graph=chain)


def test_the_page_carries_its_data_whole(chain):
    text = _Page(page(focus="b", graph=chain))
    assert json.loads(text.data["data"]) == page_data(chain, focus="b")
    assert text.data["title"] == "The bread"


@pytest.mark.parametrize(
    "title",
    [
        "</script><script>alert(1)</script>",
        "<!-- <script>",
        "</title><img src=x onerror=alert(1)>",
        "{{js}} {{data}} \\1 \\g<0>",
        "\u2028 & \u00e9 \U0001f35e",
    ],
)
def test_no_text_of_an_item_gets_out_of_its_place(title):
    graph = _graph([Link("a", "b", "mentions", label=title, source_file=title)], a=title, b="b")
    plain = _Page(page(focus="b", graph=_graph([Link("a", "b", "mentions")])))
    for focus in ("a", "b", None):
        text = _Page(page(focus=focus, graph=graph))
        assert text.tags == plain.tags
        assert json.loads(text.data["data"])["nodes"] == page_data(graph, focus=focus)["nodes"]
    assert _Page(page(focus="a", graph=graph)).data["title"] == title


def test_it_fetches_nothing(chain):
    text = _Page(page(graph=chain))
    assert not [v for k, v in text.attrs if k in ("src", "srcset") or (k == "href" and v != "data:,")]
    [policy] = [v for k, v in text.attrs if k == "content" and "default-src" in v]
    assert policy.startswith("default-src 'none';") and "connect-src" not in policy
    own = (ASSETS / "page.js").read_text(encoding="utf-8") + (ASSETS / "page.css").read_text(encoding="utf-8")
    assert not re.search(r"fetch\(|XMLHttpRequest|import\(|@import|url\(|innerHTML|insertAdjacentHTML", own)


def test_what_is_vendored_is_what_is_said():
    library = (ASSETS / "cytoscape.min.js").read_text(encoding="utf-8")
    said = (ASSETS / "VENDORED.md").read_text(encoding="utf-8")
    [version] = re.findall(r"`cytoscape.min.js` \|[^|]*\| ([\d.]+) \|", said)
    assert f'version="{version}"' in library
    assert "Permission is hereby granted" in library and (ASSETS / "cytoscape.LICENSE").exists()
    assert not re.search(r"</script|<!--", library, re.IGNORECASE)


# ---------------------------------------------------------------- the script, under node

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def _run(data, expression):
    """``expression`` over ``m`` (the script's model of ``data``) and ``p`` (what it exports)."""
    code = (
        f"const p = require({json.dumps(str(ASSETS / 'page.js'))});"
        f"const m = p.model({json.dumps(data)}); const node = (id) => m.byId.get(id);"
        f"console.log(JSON.stringify({expression}))"
    )
    done = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_the_links_of_an_item_read_from_its_side(chain):
    groups = "m.groups(node('b')).map((g) => [g.words, g.links.map((x) => [x.other.id, x.where])])"
    assert _run(page_data(chain), groups) == [
        ["superseded by", [["e", "notes/e.md:9"]]],
        ["mentioned by", [["a", "notes/a.md:3"]]],
        ["mentions", [["c", "notes/b.md:1"]]],
    ]
    assert _run(page_data(chain), "m.groups(node('d'))[0].links[0].where") is None


@needs_node
def test_a_type_of_ones_own_shows_its_direction():
    words = "[p.wording('baked_with', true), p.wording('baked_with', false)]"
    assert _run(page_data(_graph([])), words) == ["baked with →", "← baked with"]


@needs_node
def test_a_neighbour_is_drawn_once_on_a_side():
    data = page_data(_graph([Link("a", "b", "uses"), Link("a", "b", "amends"), Link("b", "a", "uses")]))
    sides = "[false, true].map((out) => m.side(node('a'), out).map((x) => x.type))"
    assert _run(data, sides) == [["uses"], ["amends"]]


@needs_node
def test_what_is_missing_from_the_page_is_counted(chain):
    data = page_data(chain, focus="b", depth=1)
    assert _run(data, "['b', 'c'].map((id) => m.missing(node(id)))") == [0, 1]


@needs_node
def test_every_word_of_a_search_counts(chain):
    found = "((r) => [r.count, r.first.map((n) => n.id)])"
    assert _run(page_data(chain), found + "(m.search('BREAD the', 9))") == [1, ["b"]]
    assert _run(page_data(chain), found + "(m.search('', 2))") == [5, ["b", "c"]]  # most linked
    assert _run(page_data(chain), found + "(m.search('rye', 9))") == [0, []]


@needs_node
@pytest.mark.parametrize(
    "text, lines",
    [
        ("short", ["short"]),
        ("a title of some words", ["a title of", "some words"]),
        ("owner/repository#12", ["owner/", "repository#1…"[:9] + "…"]),
        ("x" * 30, ["x" * 10, "x" * 9 + "…"]),
        ("", [""]),
    ],
)
def test_a_title_is_cut_at_its_words(text, lines):
    assert _run(page_data(_graph([])), f"p.cut({json.dumps(text)}, 10, 2)").split("\n") == lines
