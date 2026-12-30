// The 3D room in the Rerun web viewer: same interface as room3d.js. Everything comes from this folder; the viewer is version 0.46.1.
// The files are kept gzipped, because GitHub Pages is not sure to compress a file of 75 MB, and unpacked here.
(() => {
  const here = new URL(".", document.currentScript.src), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const VIEW = "/view/", still = matchMedia("(prefers-reduced-motion: reduce)");
  const unpack = async (url, progress) => {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`A file of the 3D view did not load (${r.status}).`);
    let got = 0;
    const count = new TransformStream({ transform(c, out) { progress((got += c.byteLength)); out.enqueue(c); } });
    return new Response(r.body.pipeThrough(count).pipeThrough(new DecompressionStream("gzip")), { headers: { "Content-Type": "application/wasm" } });
  };

  // Browsers give this function only to https and localhost pages, and the viewer names its channel with it.
  crypto.randomUUID ??= () => {
    const b = crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 15) | 64;
    b[8] = (b[8] & 63) | 128;
    return [...b].map((v, i) => ([4, 6, 8, 10].includes(i) ? "-" : "") + v.toString(16).padStart(2, "0")).join("");
  };

  window.room3d = async (root, folder, progress = () => {}) => {
    if (typeof DecompressionStream === "undefined") throw new Error("This browser is too old for the 3D view.");
    const $ = (s) => root.querySelector(s), host = $("div.r3-stage").appendChild(document.createElement("div")), dark = matchMedia("(prefers-color-scheme: dark)").matches;
    host.style.height = "100%"; // the viewer sets its own position on this element
    const probe = document.createElement("canvas");
    if (!navigator.gpu && !probe.getContext("webgl2")) throw new Error("The 3D view needs WebGL 2, which is switched off or missing in this browser.");
    const sizes = [0, 0], tell = (i) => (n) => { sizes[i] = n; progress(sizes[0] + sizes[1]); };
    const [{ WebViewer }, wasm, rrd, story] = await Promise.all([
      import(new URL("rerun/index.js", here).href), unpack(new URL("rerun/re_viewer_bg.wasm.gz", here), tell(0)),
      unpack(folder + "room.rrd.gz", tell(1)).then((r) => r.arrayBuffer()), fetch(folder + "story.json").then((r) => r.json()),
    ]);
    window.rerunWasm = wasm; // read by the one changed line of rerun/index.js
    const viewer = new WebViewer(), small = () => host.clientWidth < 600;
    await viewer.start(null, host, { width: "100%", height: "100%", hideWelcomeScreen: true, analytics: "off", checkForUpdatesOnStartup: false, theme: dark ? "dark" : "light" });
    const channel = viewer.openChannel("room");
    channel.sendRrd(new Uint8Array(rrd));
    let plan = null, store = null;
    for (let i = 0; i < 200 && !plan; i++) {
      const s = await viewer.getState().catch(() => null);
      if (s && s.recordings.length && s.views.length === 4) { plan = (await viewer.getBlueprint()).blueprint; store = s.activeStoreId; } else await sleep(50);
    }
    if (!plan) throw new Error("The recording did not open.");
    const id = (name) => Object.keys(plan).find((k) => plan[k].ViewBlueprint?.display_name === name).slice(VIEW.length);
    const room = id("Room"), side = { photo: id("Photo and mask"), depth: id("Depth from the iPad"), graph: id("Graph") };
    const row = Object.keys(plan).find((k) => plan[k].ContainerBlueprint?.container_kind === "Horizontal"), column = Object.keys(plan).find((k) => plan[k].ContainerBlueprint?.container_kind === "Vertical");
    const T = story.time, model = () => $("input[name=r3-model]:checked")?.value || "sam3";
    let step = 0, turn = 0, played = 0, eye = story.eyes[1], again = null, wide = 0, held = false; // held: the visitor has the camera now

    // The panels next to the room, and the camera. The viewer keeps the theme it was started with, so its background does too.
    async function show(panels, to) {
      const me = ++turn, live = (await viewer.getBlueprint().catch(() => null))?.blueprint[VIEW + room + "/EyeControls3D"]?.EyeControls3D;
      if (me !== turn) return;
      if (live?.position && live.look_target) eye = [[...live.position], [...live.look_target]]; // start from where the visitor has left the camera
      const back = plan[VIEW + room + "/Background"].Background;
      back.color = dark ? "#1a201f" : "#ffffff";
      // the camera and its photo are only in the first three steps
      plan[VIEW + room + "/ViewContents"].ViewContents.query = step < 4 ? ["+ $origin/**"] : ["+ $origin/**", "- $origin/ipad/**"];
      const list = small() ? [] : panels;
      plan[row].ContainerBlueprint.contents = ["view/" + room, ...(list.length ? [column.slice(1)] : [])];
      plan[row].ContainerBlueprint.col_shares = list.length ? [68, 32] : [1];
      plan[column].ContainerBlueprint.contents = list.map((k) => "view/" + side[k]);
      // the viewer refuses a layout with panels that are not in use, so they are left out
      const off = [...Object.values(side).filter((v) => !list.some((k) => side[k] === v)).map((v) => VIEW + v), ...(list.length ? [] : [column])];
      const now = Object.fromEntries(Object.entries(plan).filter(([k]) => !off.some((o) => k === o || k.startsWith(o + "/"))));
      const from = eye, eyes = plan[VIEW + room + "/EyeControls3D"].EyeControls3D, start = performance.now(), ms = still.matches ? 0 : 700;
      const wide = small() ? 1.35 : 1; // a square picture needs a farther eye
      const goal = held ? eye : [to[1].map((v, k) => v + (to[0][k] - v) * wide), to[1]];
      // measured in time, not in pictures: a slow phone shows fewer of them
      let u = 0;
      do {
        u = ms && !held ? Math.min(1, (performance.now() - start + 16) / ms) : 1;
        const s = u * u * (3 - 2 * u), mix = (a, b) => a.map((v, k) => v + (b[k] - v) * s);
        eye = [mix(from[0], goal[0]), mix(from[1], goal[1])];
        eyes.position = eye[0];
        eyes.look_target = eye[1];
        await viewer.setBlueprint(now, { kind: "recording", recording: store });
        await sleep(16);
      } while (u < 1 && me === turn && !held);
    }
    // play the recording from one time to another, then stop
    async function play(from, to) {
      const me = ++played, at = (s, playState) => viewer.setTime({ timeline: "story", durationNanos: Math.round(s * 1e9), playState });
      if (still.matches || to === undefined) return at(to ?? from, "paused");
      await at(from, "playing");
      await sleep((to - from) * 1000);
      if (me === played) await at(to, "paused");
    }
    const panels = { 1: ["photo"], 2: ["photo", "depth"], 3: ["photo"], 4: ["graph"], 5: [] };
    const steps = {
      1: () => { show(panels[1], story.eyes[1]); play(T.photo + 0.5); },
      2: () => { show(panels[2], story.eyes[2]); play(T.depth, T.lifted + 0.1); },
      3: () => { show(panels[3], story.eyes[3]); play(T.frames, T.frames + 50 * T.frame - 0.05); },
      4: () => { show(panels[4], story.eyes[4]); play(T.back + 0.5); },
      5: (view = "5") => { show([], story.eyes[view]); play(T[model() + (view === "5" ? "" : "_near")] + 0.5); },
    };
    function go(n, view) {
      step = n;
      held = false;
      wide = host.clientWidth;
      steps[n](view);
      again = () => show(panels[n], story.eyes[view || n]);
    }
    // a new size of the picture, for example a turned phone: the same view, fitted again if the visitor has not moved it
    new ResizeObserver(() => {
      clearTimeout(host.later);
      host.later = setTimeout(() => { if (again && host.clientWidth && Math.abs(host.clientWidth - wide) > 20) { wide = host.clientWidth; again(); } }, 250);
    }).observe(host);
    // The wheel scrolls the page until the visitor has clicked into the viewer. The viewer takes the focus by itself, so the focus does not tell.
    // Fingers always belong to the viewer, as in room3d.js.
    let inside = false;
    addEventListener("pointerdown", (e) => { inside = host.contains(e.target); held ||= inside; }, true);
    host.addEventListener("wheel", (e) => { if (inside) held = true; else e.stopImmediatePropagation(); }, { capture: true, passive: true });
    // The viewer keeps the Tab key for itself. Here Tab leaves it: to the first step, or back to the choice of the viewer.
    const stops = () => { for (const e of host.querySelectorAll("canvas, input")) if (e.tabIndex !== -1) e.tabIndex = -1; };
    stops();
    new MutationObserver(stops).observe(host, { childList: true, subtree: true });
    addEventListener("keydown", (e) => {
      if (e.key !== "Tab" || !host.contains(document.activeElement)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      inside = false;
      $(e.shiftKey ? "input[name=r3-viewer]:checked" : ".r3-steps h3 button").focus();
    }, true);
    if (host.contains(document.activeElement)) document.activeElement.blur();
    window.room3dRerun = viewer;
    return (n, spot) => go(n, n === 5 ? { missed: "missed", extra: "extra_" + model() }[spot] : undefined);
  };
})();
