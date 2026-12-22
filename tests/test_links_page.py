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


def test_a_page_goes_as_far_as_it_is_told(chain):
    ids = lambda **kw: {n[0] for n in json.loads(_Page(page(focus="a", graph=chain, **kw)).data["data"])["nodes"]}
    assert ids(depth=1) == {"a", "b"} and ids() == set("abce") and len(ids(limit=1)) == 2


def test_a_corpus_that_could_not_be_read_is_named(chain):
    graph = LinkGraph(chain.nodes, chain.links, {"notes": "/some/where: denied"})
    text = page(focus="b", graph=graph)
    assert json.loads(_Page(text).data["data"])["unread"] == ["notes"] and "denied" not in text


def test_a_name_that_is_not_text_does_not_keep_the_page_from_being_saved():
    graph = _graph([Link("a\udcff", "b", "mentions")])
    for focus in ("a\udcff", None):
        assert page(focus=focus, graph=graph).encode("utf-8")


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
        "</script x",
        "</script/",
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
    assert policy == (
        "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
        "img-src data:; base-uri 'none'; form-action 'none'"
    )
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


GROUPS = "m.groups(node('%s')).map((g) => [g.words, g.file, g.links.map((x) => [x.other.id, m.where(x, g)])])"


@needs_node
def test_the_links_of_an_item_read_from_its_side(chain):
    assert _run(page_data(chain), GROUPS % "b") == [
        ["← superseded by", None, [["e", "notes/e.md:9"]]],
        ["← mentioned by", None, [["a", "notes/a.md:3"]]],
        ["mentions →", None, [["c", "notes/b.md:1 · inferred"]]],
    ]
    [[words, _, [[_, where]]]] = _run(page_data(chain), GROUPS % "d")
    assert words == "← needed by" and "not from a file" in where


@needs_node
def test_a_file_that_all_links_of_a_type_share_is_said_once():
    data = page_data(
        _graph([Link("a", x, "mentions", source_file="a.md", source_line=n) for n, x in enumerate("bc", 1)])
    )
    assert _run(data, GROUPS % "a") == [["mentions →", "a.md", [["b", "line 1"], ["c", "line 2"]]]]


@needs_node
def test_each_link_says_its_file_when_they_differ():
    links = [Link(x, "a", "mentions", source_file=f"{x}.md", source_line=n) for n, x in enumerate("bc", 1)]
    said = _run(page_data(_graph(links)), GROUPS % "a")
    assert said == [["← mentioned by", None, [["b", "b.md:1"], ["c", "c.md:2"]]]]


@needs_node
def test_that_links_come_from_no_file_is_said_once():
    data = page_data(_graph([Link("a", x, "depends_on") for x in "bc"]))
    [[_, said, links]] = _run(data, GROUPS % "a")
    assert "not from a file" in said and links == [["b", ""], ["c", ""]]


@needs_node
def test_neighbours_of_the_same_title_are_told_apart():
    data = page_data(_graph([Link("a", x, "uses") for x in "bcd"], b="Plan", c="Plan"))
    same = "((is) => m.side(node('a'), true).map((x) => is(x.other)))(m.sameTitle(node('a')))"
    assert _run(data, same) == [True, True, False]


@needs_node
def test_each_type_reads_from_its_two_ends():
    read = "Object.fromEntries(%s.map((t) => [t, [p.wording(t, true), p.wording(t, false)]]))"
    said = _run(page_data(_graph([])), read % json.dumps(["blocked_by", "supersedes", "part_of", "closes"]))
    assert said == {
        "blocked_by": ["blocked by →", "← blocks"],
        "supersedes": ["supersedes →", "← superseded by"],
        "part_of": ["part of →", "← has the part"],
        "closes": ["closes →", "← closed by"],
    }


@needs_node
def test_a_type_of_ones_own_shows_its_direction():
    words = "[p.wording('baked_with', true), p.wording('baked_with', false), p.wording('constructor', true)]"
    said = _run(page_data(_graph([])), words)
    assert said == ["baked with →", "← baked with", "constructor →"]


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


# ------------------------------------------------------------- the page, in a browser


@pytest.fixture(params=[(390, 844), (1440, 900)], ids=["phone", "desktop"])
def browser_page(request, tmp_path):
    """``open(graph, focus, at="")``: the page in Chromium, where the machine has Playwright."""
    api = pytest.importorskip("playwright.sync_api")
    width, height = request.param
    with api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except api.Error:
            pytest.skip("Playwright has no Chromium here")
        tab = browser.new_page(viewport={"width": width, "height": height})
        tab.wrong = []
        tab.on("pageerror", lambda error: tab.wrong.append(str(error)))
        tab.on("console", lambda message: tab.wrong.append(message.text))
        tab.on("request", lambda r: r.url.startswith("file:") or tab.wrong.append(r.url))

        def open_(graph, focus=None, at=""):
            file = tmp_path / "links.html"
            file.write_text(page(focus=focus, graph=graph), encoding="utf-8")
            tab.goto(file.as_uri() + at)
            return tab

        yield open_
        assert tab.wrong == []
        browser.close()


def _tap_drawing(tab, *, right):
    box = tab.locator("#graph").bounding_box()
    x = box["x"] + (box["width"] - 40 if right else 40)
    tab.wait_for_timeout(350)  # a second tap at once is taken for a double one
    tab.mouse.click(x, box["y"] + 8 + 20 + 20)  # the first box, under the words of its type


def _wait_for(tab, title):
    tab.wait_for_function("(t) => document.getElementById('title').textContent === t", arg=title, timeout=5000)


def test_one_moves_around_and_comes_back(browser_page, chain):
    tab = browser_page(chain, "b")
    assert tab.inner_text("#title") == "The bread" and tab.is_hidden("#back")
    _tap_drawing(tab, right=True)
    _wait_for(tab, "c")
    tab.click("#back")
    _wait_for(tab, "The bread")
    assert tab.is_hidden("#back")
    _tap_drawing(tab, right=False)
    _wait_for(tab, "e")
    tab.wait_for_timeout(350)
    tab.click("#links button")
    _wait_for(tab, "The bread")
    assert tab.is_visible("#back")


def test_an_address_opens_its_item_and_offers_no_way_out(browser_page, chain):
    tab = browser_page(chain, None, at="#c")
    assert tab.inner_text("#title") == "c" and tab.is_hidden("#back")


def test_what_a_search_finds_is_in_sight_and_the_item_comes_back_where_it_was(browser_page):
    hub = _graph([Link("hub", f"n{i}", "mentions") for i in range(200)])
    tab = browser_page(hub, "hub")
    place = "[scrollY, document.getElementById('links').scrollTop]"
    tab.evaluate("scrollTo(0, 3000); document.getElementById('links').scrollTo(0, 3000)")
    before = tab.evaluate(place)
    assert sum(before) == 3000
    tab.fill("#search", "n1")
    top = tab.locator("#found-title").bounding_box()["y"]
    assert 0 < top < 200 and tab.inner_text("#found-title").startswith("111 items")
    tab.press("#search", "Escape")
    assert tab.evaluate(place) == before
    tab.locator("#links button").nth(50).evaluate("(e) => e.click()")
    _wait_for(tab, "n50")
    tab.click("#back")
    _wait_for(tab, "hub")
    assert tab.evaluate(place) == before


PLACE = "[scrollY, document.getElementById('links').scrollTop]"
SCROLL = "scrollTo(0, 2000); document.getElementById('links').scrollTo(0, 2000)"


def _wait_place(tab, place):
    tab.wait_for_function(f"(p) => JSON.stringify({PLACE}) === JSON.stringify(p)", arg=place, timeout=5000)


def test_each_visit_keeps_its_own_place(browser_page):
    links = [Link("hub", f"n{i}", "mentions") for i in range(200)]
    tab = browser_page(_graph(links), None)
    tab.evaluate("scrollTo(0, 700)")
    tab.wait_for_timeout(300)
    tab.locator("#found-list button").first.evaluate("(e) => e.click()")
    _wait_for(tab, "hub")
    assert tab.evaluate(PLACE) == [0, 0]
    tab.evaluate(SCROLL)
    left = tab.evaluate(PLACE)
    tab.locator("#links button").nth(50).evaluate("(e) => e.click()")
    _wait_for(tab, "n50")
    tab.locator("#links button").first.evaluate("(e) => e.click()")
    _wait_for(tab, "hub")
    assert tab.evaluate(PLACE) == [0, 0]  # come to again, not come back to
    tab.go_back()
    tab.go_back()
    _wait_for(tab, "hub")
    _wait_place(tab, left)
    tab.reload()
    _wait_place(tab, left)
    tab.go_back()
    tab.wait_for_function("!document.getElementById('found').hidden")
    assert tab.evaluate("scrollY") == 700 and tab.title() == "Links"


def test_the_item_shown_already_opens_at_its_title_from_a_search(browser_page):
    tab = browser_page(_graph([Link("hub", f"n{i}", "mentions") for i in range(200)]), "hub")
    tab.fill("#search", "hub")
    tab.locator("#found-list button").first.click()
    tab.evaluate(SCROLL)
    tab.fill("#search", "h")
    tab.locator("#found-list button").first.evaluate("(e) => e.click()")
    assert tab.inner_text("#title") == "hub" and tab.evaluate(PLACE) == [0, 0]


def test_the_second_tap_of_a_double_one_moves_no_further(browser_page):
    chain = _graph([Link(f"n{i}", f"n{i + 1}", "uses") for i in range(5)])
    tab = browser_page(chain, "n0")
    box = tab.locator("#graph").bounding_box()
    tab.mouse.dblclick(box["x"] + box["width"] - 40, box["y"] + 48)
    tab.wait_for_timeout(100)
    assert tab.inner_text("#title") == "n1"


def test_what_the_page_says_of_its_sources_shows(browser_page):
    links = [Link("a", x, "uses", source_file="notes/a.md", source_line=1) for x in "bc"]
    graph = LinkGraph(_graph(links, b="Plan", c="Plan").nodes, links, {"adrs": "denied"})
    tab = browser_page(graph, "a")
    assert tab.inner_text("#unread").endswith("missing: adrs.")
    assert tab.inner_text("#links > .where") == "notes/a.md"
    rows = tab.locator("#links li").all_inner_texts()
    assert [r.split() for r in rows] == [["Plan", "b", "line", "1"], ["Plan", "c", "line", "1"]]
    tab.fill("#search", "zzz")
    assert tab.inner_text("#found-title") == "None of the 3 items of this page"


def test_what_is_left_out_is_said_first(browser_page):
    hub = _graph([Link("hub", f"n{i}", "mentions") for i in range(600)])
    tab = browser_page(hub, "hub")
    assert "100 more links" in tab.locator("#links > *").first.inner_text()


def test_hostile_text_is_only_text(browser_page):
    title = "</script x><img src=x onerror=alert(1)>"
    tab = browser_page(_graph([Link("a", "b", title, source_file=title)], b=title), "b")
    assert tab.inner_text("#title") == title and tab.locator("img").count() == 0
