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

// The 3D room. Nothing of it is loaded before the visitor asks for it; without JavaScript the picture and all texts stay.
// Two viewers can show it: a light one of our own (room3d.js) and Rerun (room3d-rerun.js). Both have the same interface:
// window.room3d(section, folder, progress) gives a function go(step, spot).
(() => {
  const root = document.getElementById("room"), $ = (s) => root.querySelector(s), items = [...root.querySelectorAll(".r3-steps li")];
  const load = $(".r3-load"), state = $(".r3-state"), choices = Object.fromEntries([...root.querySelectorAll("input[name=r3-viewer]")].map((i) => [i.value, i]));
  const NOTES = {
    missed: { sam3: "A storage box below the TV. SAM 3 outlined it, but in too few of the frames that show it, so the pipeline dropped it.",
      gdino_sam2: "A storage box below the TV. Grounding DINO + SAM 2.1 outlined it, but in too few of the frames that show it, so the pipeline dropped it." },
    extra: { sam3: "A framed picture. It is real, but its longest side is over 0.5 m, so it is not a small object by our definition and counts as extra.",
      gdino_sam2: "A pile of paper, one of the removed objects. It was found in the right place but called a book, so it counts as one miss and one extra." },
    all: { sam3: "", gdino_sam2: "" },
  };
  const views = {}, loading = {}, broken = {}; // per viewer: its go function, whether its files are on the way, whether it failed
  let shown = null, step = 0, spot = "all", over = false;
  root.classList.add("r3-live");
  load.hidden = false;
  const model = () => $("input[name=r3-model]:checked").value, chosen = () => $("input[name=r3-viewer]:checked").value;
  const say = (text) => { if (shown) state.textContent = text; else load.textContent = text; };
  const invite = () => { load.disabled = false; load.textContent = `Open in 3D (${choices[chosen()].dataset.size} MB)`; };

  function draw() {
    $(".r3-note").textContent = step === 4 ? NOTES[spot][model()] : "";
    if (shown) views[shown](step + 1, spot);
  }
  function open(n) {
    items.forEach((li, i) => {
      li.classList.toggle("on", i === n);
      li.querySelector("h3 button").setAttribute("aria-expanded", i === n);
    });
    step = n;
    spot = "all";
    draw();
  }
  // put one viewer into the picture and take the other one out; without a name: back to the picture with the button
  function show(kind) {
    shown = kind || null;
    for (const e of root.querySelectorAll("[data-viewer]")) e.hidden = e.dataset.viewer !== kind;
    $(".r3").classList.toggle("r3-wide", kind === "rerun");
    $("picture").hidden = load.hidden = !!kind;
    $(".r3-hint").hidden = !kind;
  }
  async function start() {
    const kind = chosen(), { script, size, name } = choices[kind].dataset, stage = $(`.r3-stage[data-viewer=${kind}]`);
    if (over) return;
    if (views[kind]) { show(kind); draw(); return; }
    load.disabled = true;
    say(shown ? `Loading ${name}…` : "Loading…");
    if (loading[kind]) return;
    loading[kind] = true;
    const keys = document.activeElement === load;
    try {
      await new Promise((ok, bad) => document.head.append(Object.assign(document.createElement("script"), { src: script, onload: ok, onerror: () => bad(new Error("The 3D view did not load.")) })));
      const make = window.room3d;
      stage.addEventListener("webglcontextlost", () => drop(kind, `The browser stopped ${name}. Reload the page to start it again.`), true);
      stage.classList.add("r3-waiting"); // not seen yet, but a viewer needs its size when it starts
      stage.hidden = false;
      const go = await make(root, "room/", (n) => { if (chosen() === kind && !broken[kind]) say(`Loading${shown ? " " + name : ""}… ${(n / 1e6).toFixed(1)} of ${size} MB`); });
      stage.classList.remove("r3-waiting");
      loading[kind] = false;
      if (broken[kind]) return;
      views[kind] = go;
      if (chosen() !== kind) { stage.hidden = true; return; } // the visitor has changed the choice
      state.textContent = "";
      show(kind);
      draw();
      if (keys) items[step].querySelector("h3 button").focus({ preventScroll: true }); // the pressed button is gone
    } catch (e) { drop(kind, `${name[0].toUpperCase() + name.slice(1)} did not open: ${e.message}`); }
  }
  // one viewer does not work: the other one stays, or is offered; without both, the picture and all texts
  function drop(kind, message) {
    if (over || broken[kind]) return;
    const other = kind === "own" ? "rerun" : "own", radio = choices[kind];
    broken[kind] = true;
    loading[kind] = false;
    views[kind] = null;
    $(`.r3-stage[data-viewer=${kind}]`).hidden = true;
    if (broken[other]) return fail(message);
    if (document.activeElement === radio) choices[other].focus();
    const was = radio.checked;
    choices[other].checked = true;
    radio.disabled = true;
    if (views[other]) { if (was || shown === kind) { show(other); draw(); } }
    else { show(); if (loading[other]) { load.disabled = true; load.textContent = "Loading…"; } else invite(); }
    state.textContent = message + (views[other] ? " The other viewer is still here." : " You can open the other viewer.");
  }
  // back to the state without JavaScript: the picture and all texts
  function fail(message) {
    over = true;
    show();
    load.remove();
    root.classList.remove("r3-live");
    for (const li of items) { const h = li.querySelector("h3"); h.textContent = h.textContent; }
    $(".r3-view").append(Object.assign(document.createElement("p"), { className: "r3-error", textContent: message + " The picture and all texts are still here." }));
  }
  items.forEach((li, i) => {
    const h = li.querySelector("h3"), b = Object.assign(document.createElement("button"), { type: "button", textContent: h.textContent });
    b.setAttribute("aria-expanded", i === 0);
    h.replaceChildren(b);
    b.addEventListener("click", () => open(i));
    if (i < items.length - 1) {
      const next = Object.assign(document.createElement("button"), { type: "button", className: "r3-next", textContent: "Next step" });
      next.addEventListener("click", () => { open(i + 1); items[i + 1].querySelector("h3 button").focus({ preventScroll: true }); });
      li.querySelector("div").append(next);
    }
  });
  items[0].classList.add("on");
  invite();
  load.addEventListener("click", start);
  // while the picture is there, a choice only changes the button; once a viewer is open, the other one is loaded and takes over
  for (const i of Object.values(choices)) i.addEventListener("change", () => { state.textContent = ""; if (shown || loading[i.value]) start(); else invite(); });
  for (const b of root.querySelectorAll("[data-spot]")) b.addEventListener("click", () => { spot = b.dataset.spot; draw(); });
  for (const i of root.querySelectorAll("input[name=r3-model]")) i.addEventListener("change", () => { spot = "all"; draw(); });
})();
