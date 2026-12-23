// The page of ir.links_page: one item, what it links to and what links to it.
// The first part reads the data and touches no document, so it can be tested alone.
(function (root) {
  "use strict";

  // How a link of each type reads from its two ends; the first listed is shown first.
  // Any other type shows as it is written.
  const WORDS = {
    supersedes: ["supersedes", "superseded by"],
    amends: ["amends", "amended by"],
    blocked_by: ["blocked by", "blocks"],
    depends_on: ["depends on", "needed by"],
    part_of: ["part of", "has the part"],
    closes: ["closes", "closed by"],
    implements: ["implements", "implemented by"],
    verifies: ["verifies", "verified by"],
    answers: ["answers", "answered by"],
    replies_to: ["replies to", "replied to by"],
    derived_from: ["derived from", "source of"],
    duplicate_of: ["duplicate of", "duplicated by"],
    discusses: ["discusses", "discussed in"],
    uses: ["uses", "used by"],
  };
  const NO_FILE = "read from the index, not from a file";
  const LAST = { mentions: ["mentions", "mentioned by"] };
  const ORDER = [...Object.keys(WORDS), "", ...Object.keys(LAST)];

  // The arrow says the side, as in the drawing: `← superseded by`, `mentions →`.
  function wording(type, isOut) {
    const known = [WORDS, LAST].find((words) => Object.hasOwn(words, type));
    const words = known ? known[type][isOut ? 0 : 1] : type.replaceAll("_", " ");
    return isOut ? words + " →" : "← " + words;
  }

  function model(data) {
    const nodes = data.nodes.map(([id, title, kind, notes, degree], i) => ({
      i, id, title, kind, notes, degree, text: (title + " " + id).toLowerCase(),
    }));
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const around = nodes.map(() => []);
    data.links.forEach(([source, target, type, how, file, line]) => {
      const read = { type, how, line, file: file === null ? NO_FILE : data.files[file] };
      around[source].push({ other: nodes[target], isOut: true, ...read });
      around[target].push({ other: nodes[source], isOut: false, ...read });
    });
    const rank = (type) => ORDER.indexOf(ORDER.includes(type) ? type : "");

    // [{words, isOut, links, file}], what replaced the item before all else;
    // `file` when all its links were read from that one
    function groups(node) {
      const found = new Map();
      for (const link of around[node.i]) {
        const key = link.type + (link.isOut ? ">" : "<");
        if (!found.has(key)) {
          found.set(key, { type: link.type, words: wording(link.type, link.isOut), isOut: link.isOut, links: [] });
        }
        found.get(key).links.push(link);
      }
      for (const group of found.values()) {
        const [{ file }, ...rest] = group.links;
        group.file = rest.length && rest.every((x) => x.file === file) ? file : null;
      }
      return [...found.values()].sort((a, b) => rank(a.type) - rank(b.type) || a.isOut - b.isOut);
    }

    // Where a link was read, but for the file when its group says it
    function where(link, group) {
      const line = link.line ? (group.file ? "line " : ":") + link.line : "";
      return [(group.file ? "" : link.file) + line, link.how === "recorded" ? "" : link.how].filter(Boolean).join(" · ");
    }

    // The neighbours whose title another one has too
    function sameTitle(node) {
      const ids = new Map();
      for (const { other } of around[node.i]) ids.set(other.title, (ids.get(other.title) || new Set()).add(other.i));
      return (other) => ids.get(other.title).size > 1;
    }

    // The neighbours on one side of the drawing, each once
    function side(node, isOut) {
      const links = groups(node).filter((g) => g.isOut === isOut).flatMap((g) => g.links);
      const seen = new Set();
      return links.filter((x) => !seen.has(x.other.i) && seen.add(x.other.i));
    }

    function search(words, limit) {
      const parts = words.toLowerCase().split(/\s+/).filter(Boolean);
      const found = nodes.filter((n) => parts.every((p) => n.text.includes(p)));
      const start = (n) => (n.title.toLowerCase().startsWith(parts[0] || "") ? 0 : 1);
      found.sort((a, b) => start(a) - start(b) || b.degree - a.degree || a.i - b.i);
      return { count: found.length, first: found.slice(0, limit) };
    }

    const missing = (node) => node.degree - around[node.i].length;
    return { nodes, byId, groups, side, where, sameTitle, search, missing };
  }

  // `text` on at most `lines` lines of `width` characters
  function cut(text, width, lines) {
    const out = [];
    let rest = text.trim();
    while (rest && out.length < lines) {
      if (rest.length <= width) return [...out, rest].join("\n");
      if (out.length === lines - 1) return [...out, rest.slice(0, width - 1).trimEnd() + "…"].join("\n");
      // after the last space, or mark that a name or a path can be broken at
      const words = /^.*[\s/_#:.-]/s.exec(rest.slice(0, width + (rest[width] === " " ? 1 : 0)));
      const at = words && words[0].length > width / 3 ? words[0].length : width;
      out.push(rest.slice(0, at).trimEnd());
      rest = rest.slice(at).trimStart();
    }
    return out.join("\n");
  }

  const pages = { model, cut, wording };
  if (typeof module !== "undefined" && module.exports) module.exports = pages;
  if (!root.document) return;

  // ------------------------------------------------------------------ the page
  const $ = (id) => document.getElementById(id);
  const data = JSON.parse($("data").textContent);
  const graph = model(data);
  const MOST_FOUND = 50;
  const BOX = { height: 40, gap: 8, words: 20, font: 12, charWidth: 7.3, most: 230, wide: 840 };
  let cy = null;
  let shown = null; // an item, "list" or "search"
  let isMove = false; // a move of this page, not Back
  let movedAt = -1000;
  const pageTitle = document.title;

  $("search").placeholder = "Find among " + plural(graph.nodes.length, "item");
  if (data.unread.length) {
    $("unread").textContent = "Not read, so its links are missing: " + data.unread.join(", ") + ".";
    $("unread").hidden = false;
  }

  function el(tag, props, ...children) {
    const made = Object.assign(document.createElement(tag), props);
    made.append(...children.filter((c) => c !== null && c !== undefined));
    return made;
  }
  function plural(n, word) {
    return n + " " + word + (n === 1 ? "" : "s");
  }

  function row(node, where, withId) {
    const label = [node.title, " ", el("span", { className: "kind" }, withId ? node.id : node.kind)];
    if (node.notes) label.push(" ", el("span", { className: "kind bad" }, node.notes));
    const button = el("button", { type: "button", onclick: (event) => tap(node, event) }, ...label);
    return el("li", {}, button, where ? el("p", { className: "where" }, where) : null);
  }

  // The second tap of a double one lands on what the first one brought: it is not a choice.
  function tap(node, event) {
    if (event.detail && event.timeStamp - movedAt < 300) return;
    movedAt = event.timeStamp;
    go(node);
  }

  // Moving is a change of address, so the browser's Back and a kept address both work.
  function go(node) {
    keepPlace();
    $("search").value = "";
    const address = "#" + encodeURIComponent(node.id);
    isMove = true;
    if (location.hash === address) {
      shown = null;
      return show();
    }
    location.hash = address;
    history.replaceState({ inside: true }, ""); // so that Back is offered only where it stays here
  }

  function current() {
    try {
      return graph.byId.get(decodeURIComponent(location.hash.slice(1)));
    } catch {
      return undefined;
    }
  }

  function show() {
    const words = $("search").value.trim();
    const node = current() || graph.byId.get(data.focus);
    $("back").hidden = !(history.state && history.state.inside);
    $("found").hidden = !(words || !node);
    $("item").hidden = !!(words || !node);
    const next = words ? "search" : node || "list";
    const isNew = shown !== next;
    shown = next;
    if (typeof next === "string") {
      showFound(words);
    } else {
      if (isNew) showItem(node);
      draw(node); // before the scroll: it moves what is below
    }
    if (isNew && next !== "search") {
      const [page, list] = (!isMove && history.state && history.state.place) || [0, 0];
      window.scrollTo(0, page);
      $("links").scrollTo(0, list);
    }
    isMove = false;
  }

  // How far down the page is, kept with its place in the browser's history: before it gives
  // way to another or to a search, and after each scroll, for the browser's own Back.
  function keepPlace() {
    clearTimeout(scrolled);
    if (shown === null || shown === "search") return;
    history.replaceState({ ...history.state, place: [window.scrollY, $("links").scrollTop] }, "");
  }
  let scrolled = 0;
  const keepSoon = () => {
    clearTimeout(scrolled);
    scrolled = setTimeout(keepPlace, 200);
  };

  function showFound(words) {
    document.title = pageTitle;
    const { count, first } = graph.search(words, MOST_FOUND);
    const cutShort = count > first.length ? ", the first " + first.length : "";
    $("found-title").textContent = words
      ? (count ? plural(count, "item") + cutShort : "None of the " + plural(graph.nodes.length, "item") + " of this page")
      : "Most linked of " + plural(graph.nodes.length, "item");
    $("found-list").replaceChildren(...first.map((n) => row(n, n.id + " · " + plural(n.degree, "link"))));
  }

  function showItem(node) {
    document.title = node.title;
    $("title").textContent = node.title;
    const issue = node.kind === "issue" && /:([\w.-]+\/[\w.-]+)#(\d+)$/.exec(node.id);
    const url = issue && "https://github.com/" + issue[1] + "/issues/" + issue[2];
    $("about").replaceChildren(
      node.kind + " · ",
      url ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, node.id) : node.id,
      node.notes ? el("span", { className: "bad" }, " · " + node.notes) : "",
    );
    const missing = graph.missing(node);
    const isSame = graph.sameTitle(node);
    $("links").replaceChildren(
      missing ? el("p", { className: "note" }, plural(missing, "more link") + " of this item left out of this page.") : "",
      ...graph.groups(node).flatMap((group) => [
        el("h2", {}, group.words + " " + group.links.length),
        group.file ? el("p", { className: "where" }, group.file) : "",
        el("ul", { className: "rows" }, ...group.links.map((x) => row(x.other, graph.where(x, group), isSame(x.other)))),
      ]),
      node.degree ? "" : el("p", { className: "note" }, "Nothing links to it, and it links to nothing."),
    );
  }

  // What links to the item at its left, what it links to at its right, under the words of
  // each type. On a phone the item is a bar: its title is just above.
  function draw(node) {
    const stage = $("graph");
    const isWide = window.innerWidth >= BOX.wide;
    stage.style.height = "";
    const room = isWide ? stage.clientHeight - 2 * BOX.gap : 5 * (BOX.height + BOX.gap) + 2 * BOX.words;
    const sides = [false, true].map((isOut) => graph.side(node, isOut));
    const drawn = sides.map((links) => rowsIn(links, room));
    const bottom = Math.max(BOX.gap + BOX.height, ...drawn.map((side) => side.bottom));
    if (!isWide) stage.style.height = bottom + BOX.gap + "px";
    [["in-count", "link to it", 0], ["out-count", "it links to", 1]].forEach(([id, words, k]) => {
      const some = drawn[k].boxes.length < sides[k].length ? drawn[k].boxes.length + "/" : "";
      $(id).textContent = sides[k].length ? words + " " + some + sides[k].length : "";
    });

    // A side with nothing takes no room.
    const width = stage.clientWidth;
    const count = drawn.filter((side) => side.boxes.length).length;
    const own = isWide ? BOX.most : 28;
    const lines = 36; // the least width the lines have
    const box = Math.min(BOX.most, Math.floor((width - 16 - own) / Math.max(1, count)) - lines);
    const [left, right] = [box / 2 + 8, width - box / 2 - 8];
    const middle = count !== 1 ? width / 2 : drawn[1].boxes.length ? own / 2 + 8 : width - own / 2 - 8;
    const chars = Math.floor((box - 8) / BOX.charWidth);
    const css = getComputedStyle(document.documentElement);
    const colour = (name) => css.getPropertyValue(name).trim();
    const elements = [{
      data: { id: "focus", label: isWide ? cut(node.title, chars, 2) : "", width: own },
      position: { x: middle, y: (BOX.gap + bottom) / 2 },
      classes: "focus",
    }];
    drawn.forEach(({ boxes, headings }, k) => {
      const x = k ? right : left;
      headings.forEach(({ words, type, y }) => elements.push({
        data: { id: k + ":type " + type, label: cut(words, chars, 1), width: box }, position: { x, y }, classes: "words",
      }));
      boxes.forEach(({ link, y }) => {
        const id = k + ":" + link.other.i;
        elements.push({
          data: { id, label: cut(link.other.title, chars, 2), node: link.other.i, width: box },
          position: { x, y },
          classes: link.other.notes ? "bad" : "",
        });
        elements.push({
          data: { id: "e" + id, source: k ? "focus" : id, target: k ? id : "focus" },
          classes: (link.type === "mentions" ? "mentions " : "") + (link.how === "recorded" ? "" : "unsure"),
        });
      });
    });

    if (cy) cy.destroy();
    cy = root.cytoscape({
      container: stage,
      elements,
      layout: { name: "preset", fit: false },
      pan: { x: 0, y: 0 },
      zoom: 1,
      userPanningEnabled: false,
      userZoomingEnabled: false,
      boxSelectionEnabled: false,
      autoungrabify: true,
      autounselectify: true,
      pixelRatio: Math.max(2, window.devicePixelRatio), // letters on a canvas blur at 1
      style: [
        { selector: "node", style: {
          shape: "rectangle", width: "data(width)", height: BOX.height, label: "data(label)",
          "text-wrap": "wrap", "text-valign": "center", "text-halign": "center",
          "font-family": css.getPropertyValue("--font"), "font-size": BOX.font,
          color: colour("--primary"), "background-color": colour("--bg"),
          "border-width": 1, "border-color": colour("--border"),
        } },
        { selector: ".bad", style: { color: colour("--bad"), "border-style": "dashed" } },
        { selector: ".focus", style: {
          color: colour("--focus-fg"), "background-color": colour("--focus"), "border-color": colour("--focus"), "font-weight": "bold",
        } },
        { selector: ".words", style: {
          height: BOX.words - 6, color: colour("--muted-fg"), "background-opacity": 0, "border-width": 0,
        } },
        { selector: "edge", style: {
          width: 2, "curve-style": "straight", "line-color": colour("--fg"),
          "source-endpoint": "90deg", "target-endpoint": "270deg",
          "target-arrow-shape": "triangle", "target-arrow-color": colour("--fg"),
        } },
        { selector: ".mentions", style: { width: 1, "line-color": colour("--muted-fg"), "target-arrow-color": colour("--muted-fg") } },
        { selector: ".unsure", style: { "line-style": "dashed" } },
      ],
    });
  }

  // Where the boxes of one side go, from the top, with the words of each type above its
  // first box, as many as `room` holds: {boxes: [{link, y}], headings: [{words, y}], bottom}
  function rowsIn(links, room) {
    const [boxes, headings] = [[], []];
    let [y, type] = [BOX.gap, null];
    for (const link of links) {
      const above = link.type === type ? 0 : BOX.words;
      if (boxes.length && y + above + BOX.height > room) break;
      if (above) headings.push({ words: wording(link.type, link.isOut), type: link.type, y: y + BOX.words / 2 - 2 });
      type = link.type;
      boxes.push({ link, y: y + above + BOX.height / 2 });
      y += above + BOX.height + BOX.gap;
    }
    return { boxes, headings, bottom: y - BOX.gap };
  }

  // The drawing itself takes no touch (page.css), so that a finger on it scrolls the page.
  function drawnAt(event) {
    const { left, top } = $("graph").getBoundingClientRect();
    const [x, y] = [event.clientX - left, event.clientY - top];
    const isAt = (b) => b.x1 <= x && x <= b.x2 && b.y1 <= y && y <= b.y2;
    const [found] = cy ? cy.nodes("[node]").filter((n) => isAt(n.boundingBox({ includeLabels: false }))) : [];
    return found && graph.nodes[found.data("node")];
  }
  $("graph").parentElement.onclick = (event) => {
    const node = drawnAt(event);
    if (node) tap(node, event);
  };
  $("graph").parentElement.onmousemove = (event) => {
    event.currentTarget.style.cursor = drawnAt(event) ? "pointer" : "";
  };

  history.scrollRestoration = "manual"; // `keepPlace` does it, for the list of a wide window too
  window.addEventListener("scroll", keepSoon, { passive: true });
  $("links").addEventListener("scroll", keepSoon, { passive: true });
  window.addEventListener("popstate", () => clearTimeout(scrolled));
  $("back").onclick = () => {
    keepPlace();
    history.back();
  };
  $("search").oninput = () => {
    keepPlace();
    const isSearch = $("search").value.trim();
    show(); // without words, what was there comes back where it was left
    if (isSearch) window.scrollTo(0, 0);
  };
  $("search").onkeydown = (event) => {
    if (event.key === "Enter") {
      const [first] = $("search").value.trim() ? graph.search($("search").value, 1).first : [];
      if (first) go(first);
    } else if (event.key === "Escape") {
      $("search").value = "";
      $("search").oninput();
    }
  };
  window.addEventListener("hashchange", () => {
    $("search").value = "";
    show();
    if (!$("item").hidden) $("title").focus({ preventScroll: true });
  });
  let pending = 0;
  const redraw = () => {
    cancelAnimationFrame(pending);
    pending = requestAnimationFrame(() => $("item").hidden || draw(shown));
  };
  window.addEventListener("resize", redraw);
  window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", redraw);
  show();
})(typeof window === "undefined" ? globalThis : window);
