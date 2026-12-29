"use strict";

// Toy scene graph. Everything here is invented and scripted; nothing is a project result.
(() => {
  const ROOMS = [
    ["office", [["desk", "on", ["book", "laptop", "mouse"]], ["shelf", "in", ["headphones", "box"]]]],
    ["kitchen", [["counter", "on", ["cup", "kettle", "toaster"]]]],
  ];
  const THINGS = ROOMS.flatMap(([, anchors]) => anchors.flatMap(([, , things]) => things));
  const PLACE = {};
  for (const [, anchors] of ROOMS) for (const [a, rel, ts] of anchors) for (const t of ts) PLACE[t] = `${rel} the ${a}`;
  // Scripted outcomes with imperfect masks. Things not listed are put back correctly.
  const FAIL = {
    mouse: "seen in only a few frames, so the fusion step rejects it.",
    headphones: "outlined, but with a score below the threshold.",
    toaster: "not one of the classes the detector was asked for.",
    kettle: "found in the right place but called a bottle. The class must match, so this is one miss and one extra.",
  };

  const $ = (id) => document.getElementById(id);
  const removed = new Set();
  let done = false;
  const imperfect = () => document.querySelector("input[name=masks]:checked").value === "imperfect";
  const fails = (t) => imperfect() && t in FAIL;

  function stateOf(t) {
    if (!removed.has(t)) return "in";
    if (!done) return "removed";
    return fails(t) ? "missed" : "back";
  }
  const extras = () => {
    if (!done || !imperfect()) return [];
    const list = [["paper", "desk"]];
    if (removed.has("kettle")) list.push(["bottle", "counter"]);
    return list;
  };

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  };
  const STATE_TEXT = { removed: "removed", missed: "missed", back: "put back", extra: "extra" };

  function row(cls, rel, node) {
    const li = el("li", cls);
    const r = el("div", "row");
    r.append(el("span", "rel", rel), node);
    if (STATE_TEXT[cls]) r.append(el("span", "state", STATE_TEXT[cls]));
    li.append(r);
    return li;
  }

  function drawTree() {
    const focused = document.activeElement?.dataset?.thing;
    const root = el("ul");
    for (const [room, anchors] of ROOMS) {
      const roomLi = el("li");
      const anchorUl = el("ul");
      roomLi.append(el("span", "node room-node", room), anchorUl);
      for (const [anchor, rel, things] of anchors) {
        const aLi = el("li");
        const tUl = el("ul");
        aLi.append(el("span", "node", anchor), tUl);
        for (const t of things) {
          const b = el("button", "", t);
          b.type = "button";
          b.dataset.thing = t;
          b.setAttribute("aria-label", `${removed.has(t) ? "Restore" : "Remove"} ${t}`);
          b.addEventListener("click", () => toggle(t));
          tUl.append(row(stateOf(t), rel, b));
        }
        for (const [x, at] of extras()) if (at === anchor) tUl.append(row("extra", rel, el("span", "tag", x)));
        anchorUl.append(aLi);
      }
      root.append(roomLi);
    }
    $("tree").replaceChildren(root);
    if (focused) $("tree").querySelector(`[data-thing="${focused}"]`)?.focus();
  }

  function drawRoom() {
    for (const g of document.querySelectorAll(".obj")) {
      const id = g.dataset.id;
      const cls = id === "paper" ? (extras().length ? "extra" : "") : stateOf(id);
      g.setAttribute("class", `obj ${cls}`);
    }
  }

  function item(name, text) {
    const li = el("li");
    li.append(el("strong", "", name), `: ${text}`);
    return li;
  }

  function drawLog() {
    const n = removed.size;
    const log = $("log");
    if (!n) {
      log.replaceChildren(el("p", "", "The graph is complete, with 8 objects. Select objects to remove them, or remove two at random: 25%, about the share used in the benchmark."));
      return;
    }
    if (!done) {
      log.replaceChildren(el("p", "", `${n} of 8 objects removed from the graph. They are still in the room, so the pipeline can find them again.`));
      return;
    }
    const list = el("ul");
    const gone = THINGS.filter((t) => removed.has(t));
    for (const t of gone) list.append(item(t, fails(t) ? FAIL[t] : `put back ${PLACE[t]}.`));
    if (imperfect()) list.append(item("paper", "a real object, but nobody labelled it. Inserting it counts as a false positive."));
    const hit = gone.filter((t) => !fails(t)).length;
    const inserted = hit + extras().length;
    const score = el("p");
    score.append(el("strong", "", "Toy score"), `: ${hit} of ${n} removed objects found (recall), and ${hit} of ${inserted} insertions correct (precision).`);
    const parts = [score, list];
    if (!imperfect()) parts.push(el("p", "note", "Perfect masks never show the unlabelled paper, and they include the toaster, whose class the detectors are not asked for. In the real benchmark even perfect masks do not always give a perfect score."));
    log.replaceChildren(...parts);
  }

  function draw() {
    $("b-run").disabled = removed.size === 0 || done;
    $("b-reset").disabled = removed.size === 0;
    drawTree(); drawRoom(); drawLog();
  }
  function toggle(t) {
    done = false;
    if (!removed.delete(t)) removed.add(t);
    draw();
  }

  $("b-random").addEventListener("click", () => {
    const before = [...removed].sort().join();
    do {
      removed.clear();
      while (removed.size < 2) removed.add(THINGS[Math.floor(Math.random() * THINGS.length)]);
    } while ([...removed].sort().join() === before);
    done = false;
    draw();
  });
  $("b-run").addEventListener("click", () => { done = true; draw(); });
  $("b-reset").addEventListener("click", () => { removed.clear(); done = false; draw(); });
  for (const r of document.querySelectorAll("input[name=masks]")) r.addEventListener("change", draw);
  for (const g of document.querySelectorAll(".obj:not([data-id=paper])")) g.addEventListener("click", () => toggle(g.dataset.id));

  $("toy-controls").hidden = false;
  draw();
})();
