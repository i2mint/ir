// The page of ir.links_page: one item, what it links to and what links to it.
// The first part reads the data and touches no document, so it can be tested alone.
(function (root) {
  "use strict";

  // How a link of each type reads from its two ends; the first listed is shown first.
  // Any other type shows as it is written, with an arrow for its direction.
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
  const LAST = { mentions: ["mentions", "mentioned by"] };
  const ORDER = [...Object.keys(WORDS), "", ...Object.keys(LAST)];

  const wording = (type, isOut) => {
    const words = WORDS[type] || LAST[type];
    if (words) return words[isOut ? 0 : 1];
    return (isOut ? "" : "← ") + type.replaceAll("_", " ") + (isOut ? " →" : "");
  };

  function model(data) {
    const nodes = data.nodes.map(([id, title, kind, notes, degree], i) => ({
      i, id, title, kind, notes, degree, text: (title + " " + id).toLowerCase(),
    }));
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const around = nodes.map(() => []);
    data.links.forEach(([source, target, type, how, file, line]) => {
      const where = file === null ? null : data.files[file] + (line ? ":" + line : "");
      around[source].push({ other: nodes[target], isOut: true, type, how, where });
      around[target].push({ other: nodes[source], isOut: false, type, how, where });
    });
    const rank = (type) => ORDER.indexOf(ORDER.includes(type) ? type : "");

    // [{words, isOut, links}], what replaced the item before all else
    function groups(node) {
      const found = new Map();
      for (const link of around[node.i]) {
        const key = link.type + (link.isOut ? ">" : "<");
        if (!found.has(key)) {
          found.set(key, { type: link.type, words: wording(link.type, link.isOut), isOut: link.isOut, links: [] });
        }
        found.get(key).links.push(link);
      }
      return [...found.values()].sort((a, b) => rank(a.type) - rank(b.type) || a.isOut - b.isOut);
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
    return { nodes, byId, groups, side, search, missing };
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
  const BOX = { height: 40, gap: 8, font: 12, charWidth: 7.3, wide: 840 };
  let cy = null;
  let shown = null;

  function el(tag, props, ...children) {
    const made = Object.assign(document.createElement(tag), props);
    made.append(...children.filter((c) => c !== null && c !== undefined));
    return made;
  }
  const plural = (n, word) => n + " " + word + (n === 1 ? "" : "s");

  function row(node, where) {
    const label = [node.title, " ", el("span", { className: "kind" }, node.kind)];
    if (node.notes) label.push(" ", el("span", { className: "kind bad" }, node.notes));
    const button = el("button", { type: "button", onclick: () => go(node) }, ...label);
    return el("li", {}, button, where ? el("p", { className: "where" }, where) : null);
  }

  // Moving is a change of address, so the browser's Back and a kept address both work.
  function go(node) {
    $("search").value = "";
    const address = "#" + encodeURIComponent(node.id);
    if (location.hash === address) show();
    else location.hash = address;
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
    $("back").hidden = !location.hash;
    $("found").hidden = !(words || !node);
    $("item").hidden = !!(words || !node);
    if (words || !node) return showFound(words);
    if (shown !== node) {
      shown = node;
      showItem(node);
      window.scrollTo(0, 0);
      $("links").scrollTo(0, 0);
    }
    draw(node);
  }

  function showFound(words) {
    const { count, first } = graph.search(words, MOST_FOUND);
    const cutShort = count > first.length ? ", the first " + first.length : "";
    $("found-title").textContent = words
      ? (count ? plural(count, "item") + cutShort : "Nothing here has these words")
      : "Most linked of " + plural(graph.nodes.length, "item");
    $("found-list").replaceChildren(...first.map((n) => row(n, n.id + " · " + plural(n.degree, "link"))));
  }

  function showItem(node) {
    document.title = node.title;
    $("title").textContent = node.title;
    const issue = /^github:([\w.-]+\/[\w.-]+)#(\d+)$/.exec(node.id);
    const url = issue && "https://github.com/" + issue[1] + "/issues/" + issue[2];
    $("about").replaceChildren(
      node.kind + " · ",
      url ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, node.id) : node.id,
      node.notes ? el("span", { className: "bad" }, " · " + node.notes) : "",
    );
    const missing = graph.missing(node);
    $("links").replaceChildren(
      ...graph.groups(node).flatMap((group) => [
        el("h2", {}, group.words + " " + group.links.length),
        el("ul", { className: "rows" }, ...group.links.map((x) =>
          row(x.other, [x.where, x.how === "recorded" ? null : x.how].filter(Boolean).join(" · ")))),
      ]),
      node.degree ? "" : el("p", { className: "note" }, "Nothing links to it, and it links to nothing."),
      missing ? el("p", { className: "note" }, plural(missing, "more link") + " of this item left out of this page.") : "",
    );
  }

  // What links to the item at its left, what it links to at its right.
  function draw(node) {
    const stage = $("graph");
    const isWide = window.innerWidth >= BOX.wide;
    const step = BOX.height + BOX.gap;
    const room = isWide ? Math.max(3, Math.floor((stage.clientHeight - BOX.gap) / step)) : 5;
    const sides = [false, true].map((isOut) => graph.side(node, isOut));
    const drawn = sides.map((links) => links.slice(0, room));
    const rows = Math.max(1, ...drawn.map((links) => links.length));
    if (!isWide) stage.style.height = rows * step + 2 * BOX.gap + "px";
    else stage.style.height = "";
    [["in-count", "link to it", 0], ["out-count", "it links to", 1]].forEach(([id, words, k]) => {
      const some = drawn[k].length < sides[k].length ? drawn[k].length + "/" : "";
      $(id).textContent = sides[k].length ? words + " " + some + sides[k].length : "";
    });

    // A side with nothing takes no room.
    const width = stage.clientWidth;
    const height = stage.clientHeight;
    const columns = 1 + drawn.filter((links) => links.length).length;
    const box = Math.min(280, Math.floor((width - 16 - 32 * (columns - 1)) / columns));
    const [left, right] = [box / 2 + 8, width - box / 2 - 8];
    const middle = columns === 1 || (drawn[0].length && drawn[1].length) ? width / 2 : drawn[1].length ? left : right;
    const chars = Math.floor((box - 8) / BOX.charWidth);
    const css = getComputedStyle(document.documentElement);
    const colour = (name) => css.getPropertyValue(name).trim();
    const at = (k, i) => ({
      x: k ? right : left,
      y: height / 2 + (i - (drawn[k].length - 1) / 2) * step,
    });
    const elements = [{ data: { id: "focus", label: cut(node.title, chars, 2) }, position: { x: middle, y: height / 2 }, classes: "focus" }];
    drawn.forEach((links, k) => links.forEach((link, i) => {
      const id = k + ":" + link.other.i;
      elements.push({
        data: { id, label: cut(link.other.title, chars, 2), node: link.other.i },
        position: at(k, i),
        classes: link.other.notes ? "bad" : "",
      });
      elements.push({
        data: { id: "e" + id, source: k ? "focus" : id, target: k ? id : "focus" },
        classes: (link.type === "mentions" ? "mentions " : "") + (link.how === "recorded" ? "" : "unsure"),
      });
    }));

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
      style: [
        { selector: "node", style: {
          shape: "rectangle", width: box, height: BOX.height, label: "data(label)",
          "text-wrap": "wrap", "text-valign": "center", "text-halign": "center",
          "font-family": css.getPropertyValue("--font"), "font-size": BOX.font,
          color: colour("--primary"), "background-color": colour("--bg"),
          "border-width": 1, "border-color": colour("--border"),
        } },
        { selector: ".bad", style: { color: colour("--bad"), "border-style": "dashed" } },
        { selector: ".focus", style: {
          color: colour("--focus-fg"), "background-color": colour("--focus"), "border-color": colour("--focus"), "font-weight": "bold",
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
    if (node) go(node);
  };
  $("graph").parentElement.onmousemove = (event) => {
    event.currentTarget.style.cursor = drawnAt(event) ? "pointer" : "";
  };

  $("back").onclick = () => history.back();
  $("search").oninput = show;
  $("search").onkeydown = (event) => {
    if (event.key === "Enter") {
      const [first] = $("search").value.trim() ? graph.search($("search").value, 1).first : [];
      if (first) go(first);
    } else if (event.key === "Escape") {
      $("search").value = "";
      show();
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
