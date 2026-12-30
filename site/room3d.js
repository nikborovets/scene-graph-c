"use strict";

// One real room as a point cloud, and the way of one object through the pipeline. No libraries, no other hosts.
// Loaded by site.js when the visitor asks for it. Data: room/room.bin, made by export_cloud.py.
(() => {
  const V = {
    add: (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]], sub: (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]],
    mul: (a, s) => [a[0] * s, a[1] * s, a[2] * s], dot: (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2],
    cross: (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]],
    norm: (a) => V.mul(a, 1 / (Math.hypot(...a) || 1)), mix: (a, b, t) => a.map((x, i) => x + (b[i] - x) * t),
  };
  const smooth = (t) => { const u = Math.min(1, Math.max(0, t)); return u * u * (3 - 2 * u); };
  const still = matchMedia("(prefers-reduced-motion: reduce)");

  const CLOUD_VS = `#version 300 es
layout(location=0) in vec3 pos; layout(location=1) in vec3 rgb; layout(location=2) in vec3 normal;
layout(location=3) in float size; layout(location=4) in uint group;
uniform mat4 view; uniform vec3 lo, eye, paper; uniform float step_, px, fade; uniform sampler2D tint;
out vec3 c;
void main() {
  vec3 p = lo + pos * step_;
  gl_Position = view * vec4(p, 1.0);
  // near walls and the ceiling are seen from behind, so they drop out
  if (dot(normal * 2.0 - 1.0, eye - p) < 0.0) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
  gl_PointSize = clamp(size * px / gl_Position.w, 1.5, 48.0);
  float g = dot(rgb, vec3(0.299, 0.587, 0.114));
  c = mix(rgb, mix(vec3(g), paper, 0.5), fade);
  vec4 t = texelFetch(tint, ivec2(int(group), 0), 0);
  c = mix(c, t.rgb, t.a);
}`;
  const TRACK_VS = `#version 300 es
layout(location=0) in vec3 pos;
uniform mat4 view; uniform vec3 lo, from, color; uniform float step_, px, fly;
out vec3 c;
void main() {
  vec3 p = mix(from, lo + pos * step_, fly);
  gl_Position = view * vec4(p, 1.0);
  gl_PointSize = clamp(0.007 * px / gl_Position.w, 2.0, 30.0);
  gl_Position.z -= 0.002 * gl_Position.w;
  c = color;
}`;
  const POINT_FS = `#version 300 es
precision mediump float; in vec3 c; out vec4 o;
void main() { vec2 d = gl_PointCoord - 0.5; if (dot(d, d) > 0.25) discard; o = vec4(c, 1.0); }`;
  const LINE_VS = `#version 300 es
layout(location=0) in vec2 corner; layout(location=1) in vec3 a; layout(location=2) in vec3 b;
layout(location=3) in vec4 rgba; layout(location=4) in vec2 style;
uniform mat4 view; uniform vec2 canvas; uniform float ratio;
out vec4 col; out float across, along, dash, halfw;
void main() {
  vec4 p = view * vec4(a, 1.0), q = view * vec4(b, 1.0); float n = 0.02;
  if (p.w < n) p = mix(p, q, (n - p.w) / max(q.w - p.w, 1e-6));
  if (q.w < n) q = mix(q, p, (n - q.w) / max(p.w - q.w, 1e-6));
  vec2 s = p.xy / p.w * canvas * 0.5, t = q.xy / q.w * canvas * 0.5, d = t - s;
  d /= max(length(d), 1e-4);
  halfw = style.x * ratio * 0.5; float w = halfw + 1.0;
  vec4 c = corner.x < 0.5 ? p : q;
  c.xy += (d * (corner.x * 2.0 - 1.0) * halfw + vec2(-d.y, d.x) * corner.y * w) / (canvas * 0.5) * c.w;
  c.z -= 0.003 * c.w;
  gl_Position = c; col = rgba; across = corner.y * w; along = corner.x * length(b - a); dash = style.y;
}`;
  const LINE_FS = `#version 300 es
precision highp float; in vec4 col; in float across, along, dash, halfw; uniform float alpha; out vec4 o;
void main() {
  if (dash > 0.0 && fract(along / dash) > 0.58) discard;
  o = vec4(col.rgb, col.a * alpha * clamp(halfw + 0.5 - abs(across), 0.0, 1.0));
}`;

  const PHOTO_VS = `#version 300 es
layout(location=0) in vec3 pos; layout(location=1) in vec2 at; uniform mat4 view; out vec2 uv;
void main() { gl_Position = view * vec4(pos, 1.0); uv = at; }`;
  const PHOTO_FS = `#version 300 es
precision mediump float; in vec2 uv; uniform sampler2D photo; out vec4 o; void main() { o = vec4(texture(photo, uv).rgb, 1.0); }`;

  async function read(url) {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`The file of the room did not load (${r.status}).`);
    const raw = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
    const n = new DataView(raw.buffer).getUint32(0, true);
    const head = JSON.parse(new TextDecoder().decode(raw.subarray(4, 4 + n)));
    const part = {};
    let at = 4 + n;
    for (const [k, len] of Object.entries(head.arrays)) { part[k] = raw.slice(at, at + len); at += len; }
    const N = head.points, pos = new Uint16Array(N * 4), look = new Uint8Array(N * 4), normal = new Uint8Array(N * 4), size = new Float32Array(N);
    for (let k = 0; k < 3; k++) {
      let v = 0; // stored as differences between neighbours, low bytes first, then high bytes
      for (let i = 0; i < N; i++) {
        const z = part.pos[k * N + i] | (part.pos[(k + 3) * N + i] << 8);
        v = (v + ((z >>> 1) ^ -(z & 1))) & 65535;
        pos[i * 4 + k] = v;
        look[i * 4 + k] = (part.rgb[k * N + i] * 255) / 31;
        normal[i * 4 + k] = (part.normal[k * N + i] * 255) / 14;
      }
    }
    for (let i = 0; i < N; i++) size[i] = head.sizes[part.size[i]] * 1.7;
    return { head, pos, look, normal, size, group: part.group, track: new Uint16Array(part.track.buffer) };
  }

  class Cloud {
    constructor(canvas, labels, data) {
      Object.assign(this, { canvas, labels, texts: [], fade: 0, sides: new Map() });
      const gl = (this.gl = canvas.getContext("webgl2", { antialias: true, alpha: false }));
      this.programs = { cloud: this.program(CLOUD_VS, POINT_FS), track: this.program(TRACK_VS, POINT_FS), line: this.program(LINE_VS, LINE_FS), photo: this.program(PHOTO_VS, PHOTO_FS) };
      const h = (this.head = data.head);
      const attribute = (i, array, n, type, normal, integer) => {
        gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
        gl.bufferData(gl.ARRAY_BUFFER, array, gl.STATIC_DRAW);
        gl.enableVertexAttribArray(i);
        if (integer) gl.vertexAttribIPointer(i, n, type, 0, 0); else gl.vertexAttribPointer(i, n, type, normal, 0, 0);
      };
      gl.bindVertexArray((this.cloud = gl.createVertexArray()));
      attribute(0, data.pos, 4, gl.UNSIGNED_SHORT, false);
      attribute(1, data.look, 4, gl.UNSIGNED_BYTE, true);
      attribute(2, data.normal, 4, gl.UNSIGNED_BYTE, true);
      attribute(3, data.size, 1, gl.FLOAT, false);
      attribute(4, data.group, 1, gl.UNSIGNED_BYTE, false, true);
      gl.bindVertexArray((this.trackArray = gl.createVertexArray()));
      attribute(0, data.track, 3, gl.UNSIGNED_SHORT, false);
      gl.bindVertexArray((this.lineArray = gl.createVertexArray()));
      attribute(0, new Float32Array([0, -1, 1, -1, 0, 1, 1, 1]), 2, gl.FLOAT, false);
      gl.bindBuffer(gl.ARRAY_BUFFER, (this.lineBuffer = gl.createBuffer()));
      [3, 3, 4, 2].reduce((at, n, i) => {
        gl.enableVertexAttribArray(i + 1);
        gl.vertexAttribPointer(i + 1, n, gl.FLOAT, false, 48, at * 4);
        gl.vertexAttribDivisor(i + 1, 1);
        return at + n;
      }, 0);
      gl.bindVertexArray((this.photoArray = gl.createVertexArray()));
      attribute(0, new Float32Array(12), 3, gl.FLOAT, false);
      this.photoBuffer = gl.getParameter(gl.ARRAY_BUFFER_BINDING);
      attribute(1, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), 2, gl.FLOAT, false);
      gl.bindVertexArray(null);
      this.picture = null; // a photo and its place, when one is shown in the room
      this.tint = gl.createTexture();
      this.points = { from: 0, to: 0, fly: 1, apex: [0, 0, 0] };
      this.count = 0;
      this.paper = [1, 1, 1];
      this.ink = [0, 0.4, 0.35];
      this.camera = { target: [0, 0, 0], yaw: 0, pitch: 0.7, dist: 8 };
      this.paint(new Map());
    }

    program(vs, fs) {
      const gl = this.gl, p = gl.createProgram();
      for (const [type, text] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
        const s = gl.createShader(type);
        gl.shaderSource(s, text);
        gl.compileShader(s);
        gl.attachShader(p, s);
      }
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("The 3D view did not start: " + gl.getProgramInfoLog(p));
      const u = {};
      for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) { const { name } = gl.getActiveUniform(p, i); u[name] = gl.getUniformLocation(p, name); }
      return { p, u };
    }

    // map: number of a removed object (1, 2, ...) -> [r, g, b, strength]
    paint(map) {
      const gl = this.gl, data = new Uint8Array(256 * 4);
      for (const [i, c] of map) c.forEach((v, k) => (data[i * 4 + k] = Math.round(v * 255)));
      gl.bindTexture(gl.TEXTURE_2D, this.tint);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 256, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, data);
      for (const f of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, f, gl.NEAREST);
      this.dirty = true;
    }

    // the photo in the pyramid of its camera; corners: top left, top right, bottom left, bottom right
    showPhoto(corners) {
      const gl = this.gl;
      this.picture = corners && this.photo;
      if (corners) { gl.bindBuffer(gl.ARRAY_BUFFER, this.photoBuffer); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(corners.flat()), gl.STATIC_DRAW); }
      this.dirty = true;
    }

    setPhoto(image) {
      const gl = this.gl;
      gl.bindTexture(gl.TEXTURE_2D, (this.photo = gl.createTexture()));
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB8, gl.RGB, gl.UNSIGNED_BYTE, image);
      gl.generateMipmap(gl.TEXTURE_2D);
    }

    // rows of [a, b, [r, g, b, alpha], width in px, dash in m]
    setLines(rows) {
      const gl = this.gl;
      gl.bindBuffer(gl.ARRAY_BUFFER, this.lineBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(rows.flatMap(([a, b, c, w, d]) => [...a, ...b, ...c, w, d || 0])), gl.DYNAMIC_DRAW);
      this.count = rows.length;
      this.dirty = true;
    }

    // [{ at, text, cls, rank }]; of two names that would overlap the one with the higher rank is shown
    setNames(texts) {
      this.labels.textContent = "";
      for (const t of texts) {
        t.el = Object.assign(document.createElement("span"), { className: t.cls || "", textContent: t.text });
        this.labels.append(t.el);
        t.w = t.el.offsetWidth;
        t.h = t.el.offsetHeight;
      }
      this.texts = texts;
      this.dirty = true;
    }

    matrix() {
      const { yaw, pitch, dist, target } = this.camera, { clientWidth: w, clientHeight: h } = this.canvas;
      const out = [Math.cos(pitch) * Math.cos(yaw), Math.cos(pitch) * Math.sin(yaw), Math.sin(pitch)];
      const eye = V.add(target, V.mul(out, dist)), right = V.norm(V.cross([0, 0, 1], out)), up = V.cross(out, right);
      const f = 1 / Math.tan(0.36), near = 0.05, far = 60, z = -(far + near) / (far - near);
      this.frame = { eye, right, up, out, f };
      const row = (v) => [...v, -V.dot(v, eye)], X = row(right), Y = row(up), Z = row(out), m = new Float32Array(16);
      for (let c = 0; c < 4; c++) { m[c * 4] = (X[c] * f * h) / w; m[c * 4 + 1] = Y[c] * f; m[c * 4 + 2] = Z[c] * z; m[c * 4 + 3] = -Z[c]; }
      m[14] -= (2 * far * near) / (far - near);
      return m;
    }

    screen(p) {
      const m = this.view, w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15];
      const x = (m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12]) / w, y = (m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13]) / w;
      return [((x + 1) / 2) * this.canvas.clientWidth, ((1 - y) / 2) * this.canvas.clientHeight, w];
    }

    draw() {
      const gl = this.gl, c = this.canvas, ratio = Math.min(2, devicePixelRatio || 1);
      const w = Math.round(c.clientWidth * ratio), h = Math.round(c.clientHeight * ratio);
      if (!w || !h) return;
      if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
      this.view = this.matrix();
      const px = (h / 2) * this.frame.f, head = this.head;
      gl.viewport(0, 0, w, h);
      gl.clearColor(...this.paper, 1);
      gl.depthMask(true);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      gl.disable(gl.BLEND);
      const use = ({ p, u }, values) => {
        gl.useProgram(p);
        gl.uniformMatrix4fv(u.view, false, this.view);
        for (const [k, v] of Object.entries(values)) if (u[k]) typeof v === "number" ? gl.uniform1f(u[k], v) : v.length === 2 ? gl.uniform2fv(u[k], v) : gl.uniform3fv(u[k], v);
      };
      use(this.programs.cloud, { lo: head.lo, step_: head.step, px, eye: this.frame.eye, paper: this.paper, fade: this.fade });
      gl.bindTexture(gl.TEXTURE_2D, this.tint);
      gl.bindVertexArray(this.cloud);
      gl.drawArrays(gl.POINTS, 0, head.points);
      if (this.points.to > this.points.from) {
        use(this.programs.track, { lo: head.lo, step_: head.step, px, color: this.ink, fly: this.points.fly, from: this.points.apex });
        gl.bindVertexArray(this.trackArray);
        gl.drawArrays(gl.POINTS, this.points.from, this.points.to - this.points.from);
      }
      if (this.picture) {
        use(this.programs.photo, {});
        gl.bindTexture(gl.TEXTURE_2D, this.picture);
        gl.bindVertexArray(this.photoArray);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
      if (this.count) {
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.depthMask(false);
        use(this.programs.line, { canvas: [w, h], ratio });
        gl.bindVertexArray(this.lineArray);
        for (const [test, alpha] of [[gl.GREATER, 0.4], [gl.LEQUAL, 1]]) { // hidden parts are fainter
          gl.depthFunc(test);
          gl.uniform1f(this.programs.line.u.alpha, alpha);
          gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, this.count);
        }
      }
      gl.bindVertexArray(null);
      this.place();
      this.dirty = false;
    }

    place() {
      const taken = [...(this.avoid || [])], W = this.canvas.clientWidth, H = this.canvas.clientHeight;
      const list = this.texts.map((t) => ({ t, s: this.screen(t.at) })).sort((a, b) => (b.t.rank || 0) - (a.t.rank || 0) || a.s[2] - b.s[2]);
      for (const { t, s } of list) {
        const spots = [[-t.w / 2, -t.h - 9], [11, -t.h / 2], [-t.w - 11, -t.h / 2], [-t.w / 2, 9]], last = this.sides.get(t.text + t.at);
        let shown = false;
        for (const k of last === undefined ? [0, 1, 2, 3] : [last, 0, 1, 2, 3]) {
          const x = s[0] + spots[k][0], y = s[1] + spots[k][1];
          if (s[2] < 0.05 || x < 2 || y < 2 || x + t.w > W - 2 || y + t.h > H - 2) continue;
          if (taken.some((r) => x < r[2] + 2 && x + t.w > r[0] - 2 && y < r[3] + 1 && y + t.h > r[1] - 1)) continue;
          taken.push([x, y, x + t.w, y + t.h]);
          t.el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
          this.sides.set(t.text + t.at, k);
          shown = true;
          break;
        }
        t.el.style.visibility = shown ? "visible" : "hidden";
      }
    }

    // everything that moves: `run(u)` is called with u from 0 to 1
    play(ms, run) {
      const start = performance.now(), id = (this.playing = {});
      if (still.matches || !ms || this.instant) { run(1); this.dirty = true; return; }
      const tick = () => {
        if (this.playing !== id) return;
        const u = Math.min(1, (performance.now() - start) / ms);
        run(u);
        this.dirty = true;
        if (u < 1) setTimeout(tick, 16); // not requestAnimationFrame: it stops in a hidden tab
      };
      tick();
    }

    glide(to, ms, also = () => {}) {
      const from = { ...this.camera };
      from.yaw = to.yaw + ((((from.yaw - to.yaw) % (2 * Math.PI)) + 3 * Math.PI) % (2 * Math.PI)) - Math.PI;
      this.play(ms, (u) => {
        if (!this.held) {
          const s = smooth((u * ms) / Math.min(ms || 1, 1100));
          for (const k of ["yaw", "pitch", "dist"]) this.camera[k] = from[k] + (to[k] - from[k]) * s;
          this.camera.target = V.mix(from.target, to.target, s);
        }
        also(u);
      });
    }

    start() {
      const frame = () => { if (this.dirty) this.draw(); requestAnimationFrame(frame); };
      requestAnimationFrame(frame);
      new ResizeObserver(() => { this.resized?.(); this.dirty = true; }).observe(this.canvas);
      const c = this.canvas, fingers = new Map(), cam = this.camera;
      let gap = 0;
      const turn = (dx, dy, k = 0.006) => { cam.yaw -= dx * k; cam.pitch = Math.min(1.5, Math.max(-0.1, cam.pitch + dy * k)); };
      const move = (dx, dy) => {
        const k = (2 * cam.dist) / this.frame.f / c.clientHeight;
        cam.target = V.add(cam.target, V.add(V.mul(this.frame.right, -dx * k), V.mul(this.frame.up, dy * k)));
      };
      const zoom = (f) => { cam.dist = Math.min(20, Math.max(0.4, cam.dist * f)); };
      const mine = () => { this.held = true; this.dirty = true; }; // the visitor has the camera now
      this.zoom = (f) => { zoom(f); mine(); };
      c.addEventListener("pointerdown", (e) => { c.setPointerCapture(e.pointerId); fingers.set(e.pointerId, [e.clientX, e.clientY]); gap = 0; });
      c.addEventListener("pointermove", (e) => {
        const last = fingers.get(e.pointerId);
        if (!last) return;
        const dx = e.clientX - last[0], dy = e.clientY - last[1];
        fingers.set(e.pointerId, [e.clientX, e.clientY]);
        if (fingers.size === 2) {
          const [p, q] = [...fingers.values()], now = Math.hypot(p[0] - q[0], p[1] - q[1]);
          if (gap) zoom(gap / now);
          gap = now;
          move(dx / 2, dy / 2);
        } else if (e.shiftKey || e.buttons & 2) move(dx, dy);
        else turn(dx, dy, e.pointerType === "touch" ? 0.009 : 0.006); // a phone is narrow: one swipe across it is half a turn
        mine();
      });
      for (const n of ["pointerup", "pointercancel"]) c.addEventListener(n, (e) => fingers.delete(e.pointerId));
      c.addEventListener("contextmenu", (e) => e.preventDefault());
      // the wheel zooms only after a click into the picture, so that it does not stop the page from scrolling
      c.addEventListener("wheel", (e) => {
        if (document.activeElement !== c && !e.ctrlKey) return;
        e.preventDefault();
        zoom(Math.exp(Math.max(-60, Math.min(60, e.deltaY)) * (e.ctrlKey ? 0.01 : 0.002)));
        mine();
      }, { passive: false });
      c.addEventListener("keydown", (e) => {
        const d = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] }[e.key];
        if (d) turn(...d); else if (e.key === "+" || e.key === "=") zoom(0.88); else if (e.key === "-") zoom(1.14); else return;
        e.preventDefault();
        mine();
      });
    }
  }

  const box = (c, s, color, width, dash) => {
    const at = (i) => [0, 1, 2].map((k) => c[k] + ((i >> k) & 1 ? 0.5 : -0.5) * s[k]), out = [];
    for (let i = 0; i < 8; i++) for (const bit of [1, 2, 4]) if (!(i & bit)) out.push([at(i), at(i | bit), color, width, dash]);
    return out;
  };

  // root: the section; folder: where room.bin is
  window.room3d = async (root, folder) => {
    if (!document.createElement("canvas").getContext("webgl2")) throw new Error("The 3D view needs WebGL 2, which is switched off or missing in this browser.");
    if (typeof DecompressionStream === "undefined") throw new Error("This browser is too old for the 3D view.");
    const image = Object.assign(new Image(), { src: folder + "frame.webp" });
    const [data] = await Promise.all([read(folder + "room.bin"), image.decode()]);
    const $ = (s) => root.querySelector(s), head = data.head, nodes = Object.fromEntries(head.nodes.map((n) => [n.id, n]));
    const view = new Cloud($("canvas.r3-stage"), $(".r3-names"), data), PHOTO = 462, small = () => view.canvas.clientWidth < 480;
    const run = () => head.runs.find((r) => r.key === ($("input[name=r3-model]:checked")?.value || "sam3"));
    const way = head.runs[0].path, first = head.runs[0].pred.find((p) => p.id === way.pred), key = nodes[head.object], desk = nodes[head.parent[head.object][0]];
    const starts = way.n.reduce((a, n) => [...a, a[a.length - 1] + n], [0]), shot = way.frames.indexOf(PHOTO);
    const place = (i, x = 0, y = 0, z = 0) => { const r = way.pose[i]; return [0, 1, 2].map((k) => r[k * 4] * x + r[k * 4 + 1] * y + r[k * 4 + 2] * z + r[k * 4 + 3]); };
    const top = head.core[0][2] + 2.45, above = (n) => [n.p[0], n.p[1], top];
    let color = {}, step = 0;
    view.setPhoto(image);

    function colors() {
      const css = getComputedStyle(document.documentElement);
      for (const k of ["accent", "miss", "extra", "soft", "ink", "panel"]) {
        const v = parseInt(css.getPropertyValue("--" + k).trim().slice(1), 16);
        color[k] = [(v >> 16) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255];
      }
      color.camera = matchMedia("(prefers-color-scheme: dark)").matches ? [0.5, 0.72, 1] : [0.08, 0.36, 0.86];
      view.paper = color.panel;
      view.ink = color.accent;
    }
    const corners = (i, size) => {
      const { K, size: [w, h] } = head.camera;
      return [[0, 0], [w, 0], [0, h], [w, h]].map(([u, v]) => place(i, ((u - K[2]) / K[0]) * size, ((v - K[5]) / K[4]) * size, size));
    };
    const trackPoint = (i) => [0, 1, 2].map((k) => head.lo[k] + data.track[i * 3 + k] * head.step);
    const pyramid = (i, size, alpha = 1, width = 2.2) => {
      const { K, size: [w, h] } = head.camera, c = [[0, 0], [w, 0], [w, h], [0, h]].map(([u, v]) => place(i, ((u - K[2]) / K[0]) * size, ((v - K[5]) / K[4]) * size, size));
      return c.flatMap((p, k) => [[place(i), p, [...color.camera, alpha], width], [p, c[(k + 1) % 4], [...color.camera, alpha], width]]);
    };
    // the picture is wide on a desktop and square on a phone
    const fit = (dist) => dist * Math.max(1, 1.2 / (view.canvas.clientWidth / view.canvas.clientHeight));
    const look = (target, yaw, pitch, dist) => ({ target, yaw: (yaw * Math.PI) / 180, pitch: (pitch * Math.PI) / 180, dist: fit(dist) });
    const middle = [0, 1, 2].map((k) => (head.core[0][k] + head.core[1][k]) / 2);
    const sample = [];
    for (let i = 0; i < head.points; i += 150) {
      const p = [0, 1, 2].map((k) => head.lo[k] + data.pos[i * 4 + k] * head.step);
      if (p.every((v, k) => v > head.core[0][k] && v < head.core[1][k])) sample.push(p);
    }
    // the camera from which the whole room fills the picture
    function whole() {
      const saved = view.camera, W = view.canvas.clientWidth, H = view.canvas.clientHeight, points = [...sample, ...head.nodes.filter((n) => n.level === "anchor").map(above)];
      const cam = (view.camera = { target: middle, yaw: (195 * Math.PI) / 180, pitch: (small() ? 58 : 45) * (Math.PI / 180), dist: 12 });
      for (let i = 0; i < 12; i++) {
        view.view = view.matrix();
        const s = points.map((p) => view.screen(p)), xs = s.map((p) => p[0]), ys = s.map((p) => p[1]);
        const [l, r, t, b] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)], k = (2 * cam.dist) / view.frame.f / H;
        cam.target = V.add(cam.target, V.add(V.mul(view.frame.right, ((l + r - W) / 2) * k), V.mul(view.frame.up, ((H - t - b) / 2) * k)));
        cam.dist *= Math.max((r - l) / (W - 28), (b - t) / (H - 44)) ** 0.8;
      }
      view.camera = saved;
      return { ...cam };
    }

    const steps = {
      1() { // one photo
        view.fade = 0;
        view.points.to = 0;
        view.setLines(pyramid(shot, 0.3));
        view.showPhoto(corners(shot, 0.3));
        view.setNames([{ at: place(shot), text: "iPad", cls: "cam", rank: 2 }, { at: key.c, text: "keyboard", rank: 3 }]);
        view.glide(look(V.add(first.c, [-0.2, -0.1, 0.1]), 240, 27, 1.9), 1100);
      },
      2() { // the mask becomes 3D points
        view.fade = 0.55;
        view.showPhoto(corners(shot, 0.3));
        view.setNames([{ at: place(shot), text: "iPad", cls: "cam", rank: 2 }]);
        const apex = place(shot), rays = [];
        for (let i = 0, n = starts[shot + 1] - starts[shot]; i < 40; i++) rays.push(trackPoint(starts[shot] + Math.floor(((i + 0.5) / 40) * n)));
        Object.assign(view.points, { from: starts[shot], to: starts[shot + 1], apex: place(shot), fly: 0 });
        view.glide(look(V.add(first.c, [-0.2, -0.1, 0.1]), 235, 30, 1.45), 2600, (u) => {
          const f = (view.points.fly = smooth((u * 2600 - 500) / 1700));
          view.setLines([...pyramid(shot, 0.3), ...rays.map((p) => [apex, V.mix(apex, p, f), [...color.camera, 0.35], 1])]);
        });
      },
      3() { // many frames, one object
        view.fade = 0.55;
        view.setNames([]);
        Object.assign(view.points, { from: 0, fly: 1 });
        let shown = -1;
        view.glide(look(V.add(first.c, [-0.3, -0.05, 0.1]), 235, 38, 1.9), 4200, (u) => {
          const n = Math.max(1, Math.round(smooth((u * 4200 - 500) / 3600) * way.frames.length));
          if (n === shown) return;
          shown = n;
          view.points.to = starts[n];
          const path = [];
          for (let i = 1; i < n; i++) path.push([place(i - 1), place(i), [...color.camera, 0.55], 1.6]);
          for (let i = 0; i < n - 1; i += 7) path.push(...pyramid(i, 0.12, 0.5, 1.2));
          view.setLines([...path, ...pyramid(n - 1, 0.2)]);
          $(".r3-frames").textContent = n < way.frames.length ? `Merging frame ${n} of ${way.frames.length}` : "";
        });
      },
      4() { // back in the graph
        view.fade = 0.55;
        Object.assign(view.points, { from: 0, to: starts[way.frames.length], fly: 1 });
        const g = [...color.accent, 1];
        view.setLines([...box(first.c, first.s, g, 2.4), [above(desk), first.p, g, 2.4]]);
        view.setNames([{ at: above(desk), text: "desk", cls: "furn", rank: 3 }, { at: V.mix(above(desk), first.p, 0.45), text: "on", cls: "rel", rank: 4 }, { at: first.p, text: "keyboard, put back", cls: "back", rank: 5 }]);
        view.glide(look([first.c[0] - 0.1, first.c[1] - 0.4, 1.6], 212, 14, 2.9), 1200);
      },
      5(target, only) { // the whole room, or one object of it
        view.fade = 0.62;
        view.points.to = 0;
        const r = run(), lines = [], names = [], tints = new Map(), found = new Set(r.pred.map((p) => p.of));
        head.removed.forEach((id, i) => {
          const n = nodes[id], back = found.has(id);
          tints.set(i + 1, [...(back ? color.accent : color.miss), 0.7]);
          if (back) return;
          lines.push(...box(n.c, n.s.map((v) => Math.max(v, 0.05)), [...color.miss, 1], 1.6, 0.05));
          names.push({ at: n.p, text: n.label, cls: "miss", rank: 1, id });
        });
        for (const p of r.pred) {
          const c = p.of ? color.accent : color.extra;
          lines.push(...box(p.c, p.s, [...c, 1], 2.2));
          names.push({ at: p.p, text: p.label, cls: p.of ? "back" : "extra", rank: p.of ? 5 : 4, id: p.id });
          if (p.anchor && !target) lines.push([above(nodes[p.anchor]), p.p, [...c, 0.8], 1.6]);
        }
        if (!target) for (const n of head.nodes) if (n.level === "anchor") names.push({ at: above(n), text: n.label, cls: "furn", rank: 3 });
        view.paint(tints);
        view.setLines(lines);
        view.setNames(names.filter((n) => (only ? only.includes(n.id) : !small() || n.cls !== "miss")));
        view.glide(target || whole(), 1200);
      },
    };

    let again = null, wide = 0;
    function go(n, target, only) {
      view.showPhoto(null);
      step = n;
      again = () => go(n);
      wide = view.canvas.clientWidth;
      view.held = false;
      if (n !== 5) view.paint(new Map());
      steps[n](target, only);
      view.dirty = true;
    }
    // the same step or object again, without the movement: new colours, or a new size of the picture
    function refresh(refit) {
      if (!again) return;
      const same = again, camera = { ...view.camera }, held = view.held;
      view.instant = true;
      same();
      again = same;
      view.instant = false;
      if (held || !refit) { Object.assign(view.camera, camera); view.held = held; }
      view.dirty = true;
    }
    const spots = {
      missed: () => go(5, look(V.add(nodes.obj_17.c, [0, -0.15, 0.15]), 195, 30, 1.5), ["obj_17"]),
      extra() {
        const sam = run().key === "sam3", p = run().pred.filter((q) => !q.of)[sam ? 2 : 0];
        go(5, look(p.c, sam ? 80 : 200, sam ? 12 : 24, sam ? 1.35 : 1.8), sam ? [p.id] : [p.id, "obj_169"]);
      },
    };
    $(".r3-in").addEventListener("click", () => view.zoom(0.8));
    $(".r3-out").addEventListener("click", () => view.zoom(1.25));
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { colors(); refresh(false); });
    colors();
    view.resized = () => { // names stay clear of the zoom buttons
      const a = view.canvas.getBoundingClientRect(), b = $(".r3-zoom").getBoundingClientRect();
      view.avoid = [[b.left - a.left - 4, b.top - a.top - 4, a.width, a.height]];
      clearTimeout(view.later);
      view.later = setTimeout(() => { if (view.canvas.clientWidth && Math.abs(view.canvas.clientWidth - wide) > 20) refresh(true); }, 200);
    };
    view.camera = { ...view.camera, ...whole() };
    view.start();
    window.room3dView = Object.assign(view, { whole });
    return (n, spot) => { again = (n === 5 && spots[spot]) || (() => go(n)); const act = again; act(); again = act; };
  };
})();
