// Curve editor for the Web Only image (modules/web/curve_editor.yaml)
//
// Shows the five points of modules/temperature_curve.yaml as a curve on a grid
// and lets the user drag them. It replaces the ten sliders Curve Temperature 1
// to 5 and Curve Speed 1 to 5 in the standard ESPHome web UI.
//
// tools/build_web_ui.py puts this file in front of the unchanged standard UI
// script of the pinned ESPHome release and writes fancontroller-ui.js, which
// the board serves as /0.js. Edit this file, never the bundle, and run the
// tool afterwards.
//
// Both scripts end up in ONE module. Everything here therefore lives inside
// the function below: a top-level name could clash with a name of the
// standard UI and break the whole page.
//
// How it works:
//   1. Before the standard UI runs, window.EventSource is replaced by a
//      subclass. The standard UI creates window.source with it.
//   2. The subclass wraps every "state" listener of the standard UI. Events of
//      the ten curve numbers do not reach the standard UI, so their slider
//      rows never appear. The editor receives them instead and keeps the
//      latest data per entity.
//   3. If the editor fails, at start or later, the filter is switched off and
//      the kept data is handed to the standard UI, so the sliders appear as
//      before. The rest of the page is never affected.
//
// Saving: on release, one POST per changed value with an empty body, so the
// browser sends Content-Length: 0 (see modules/web_only.yaml, without it
// ESPHome logs the request URL).

(() => {
  const POINTS = 5;
  const TEMP_IDS = [];
  const SPEED_IDS = [];
  for (let i = 1; i <= POINTS; i++) {
    TEMP_IDS.push(`number/Curve Temperature ${i}`);
    SPEED_IDS.push(`number/Curve Speed ${i}`);
  }
  const CURVE_IDS = new Set([...TEMP_IDS, ...SPEED_IDS]);
  const TEMPERATURE_ID = "sensor/Temperature";
  const OUTPUT_SUFFIX = " Curve Output";
  const PLACE_TIMEOUT_MS = 2000;

  // Latest data per entity: the fields of the first (full) event merged with
  // every later state event.
  const entities = new Map();
  // State listeners of the standard UI: { fn, wrapped }
  const stockListeners = [];
  let filterOn = true;
  let failed = false;
  let source = null;
  let editor = null;
  let outputId = null;
  // The event the own listener parsed last, so the filter does not parse it again
  let lastEvent = null;
  let lastId = null;

  const callListener = (fn, target, ev) =>
    typeof fn === "function" ? fn.call(target, ev) : fn.handleEvent(ev);

  // Fallback: show the standard sliders and leave the page to the standard UI.
  const fail = (err) => {
    if (failed) return;
    failed = true;
    filterOn = false;
    console.error("fc-curve-editor: showing the standard sliders instead", err);
    try {
      if (editor) editor.remove();
    } catch (e) {
      // nothing left to clean up
    }
    for (const id of CURVE_IDS) {
      const data = entities.get(id);
      if (!data) continue;
      const ev = new MessageEvent("state", { data: JSON.stringify(data) });
      for (const rec of stockListeners.slice()) {
        try {
          callListener(rec.fn, source, ev);
        } catch (e) {
          console.error(e);
        }
      }
    }
  };

  const eventId = (ev) => {
    if (ev === lastEvent) return lastId;
    try {
      const d = JSON.parse(ev.data);
      return d.name_id || d.id;
    } catch (e) {
      return null;
    }
  };

  const isOutputId = (id) => typeof id === "string" && id.startsWith("sensor/") && id.endsWith(OUTPUT_SUFFIX);

  // Own state listener; runs before the listeners of the standard UI.
  const onState = (ev) => {
    if (failed) return;
    let d;
    try {
      d = JSON.parse(ev.data);
    } catch (e) {
      return;
    }
    const id = d.name_id || d.id;
    lastEvent = ev;
    lastId = id;
    if (!(CURVE_IDS.has(id) || id === TEMPERATURE_ID || isOutputId(id))) return;
    if (isOutputId(id) && outputId === null) outputId = id;
    entities.set(id, Object.assign(entities.get(id) || {}, d));
    try {
      if (editor) editor.changed(id);
    } catch (e) {
      fail(e);
    }
  };

  // --- Event filter -------------------------------------------------------

  const NativeEventSource = window.EventSource;
  if (typeof NativeEventSource !== "function") return;

  class FilteredEventSource extends NativeEventSource {
    constructor(url, init) {
      super(url, init);
      source = this;
      NativeEventSource.prototype.addEventListener.call(this, "state", onState);
    }

    addEventListener(type, fn, options) {
      if (type !== "state" || !fn) return super.addEventListener(type, fn, options);
      let rec = stockListeners.find((r) => r.fn === fn);
      if (!rec) {
        rec = {
          fn,
          wrapped(ev) {
            if (filterOn && typeof ev.data === "string" && ev.data.includes("Curve ") && CURVE_IDS.has(eventId(ev))) {
              return undefined;
            }
            return callListener(fn, this, ev);
          },
        };
        stockListeners.push(rec);
      }
      return super.addEventListener(type, rec.wrapped, options);
    }

    removeEventListener(type, fn, options) {
      if (type === "state") {
        const i = stockListeners.findIndex((r) => r.fn === fn);
        if (i !== -1) {
          super.removeEventListener(type, stockListeners[i].wrapped, options);
          stockListeners.splice(i, 1);
          return undefined;
        }
      }
      return super.removeEventListener(type, fn, options);
    }
  }
  window.EventSource = FilteredEventSource;

  // --- Editor element -----------------------------------------------------

  const SVG_NS = "http://www.w3.org/2000/svg";
  const PAD = { left: 44, right: 14, top: 14, bottom: 34 };

  const svgEl = (name, attrs, parent) => {
    const el = document.createElementNS(SVG_NS, name);
    for (const k in attrs) el.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(el);
    return el;
  };

  const num = (v) => {
    const n = typeof v === "number" ? v : parseFloat(v);
    return Number.isFinite(n) ? n : NaN;
  };

  const decimalsOf = (step) => {
    const s = String(step);
    const i = s.indexOf(".");
    return i === -1 ? 0 : s.length - i - 1;
  };

  // Grid spacing: 1, 2, 2.5 or 5 times a power of ten, about `count` lines
  const niceStep = (range, count) => {
    const raw = range / Math.max(count, 1);
    const pow = 10 ** Math.floor(Math.log10(raw));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * pow >= raw) return m * pow;
    return 10 * pow;
  };

  const fmt = (v, decimals) => (Number.isFinite(v) ? v.toFixed(decimals) : "–");

  const STYLE = `
    :host { display: block; margin-bottom: 1em; }
    .head { padding: .5em 1.5em; background-color: #7f7f7f4d; border-radius: 12px 12px 0 0;
            display: flex; justify-content: space-between; gap: 1em; flex-wrap: wrap; user-select: none; }
    .live { opacity: .8; }
    .box { border: 1px solid #7f7f7f4d; border-radius: 0 12px 12px 12px; padding: 8px; }
    svg { display: block; width: 100%; touch-action: none; user-select: none; -webkit-user-select: none; }
    .grid { stroke: #7f7f7f33; stroke-width: 1; }
    .axis { stroke: #7f7f7f99; stroke-width: 1; }
    .label { fill: currentColor; opacity: .7; font-size: 12px; }
    .curve { fill: none; stroke: var(--primary-color, #03a9f4); stroke-width: 2.5; stroke-linejoin: round; }
    .temp { stroke: #e8a33d; stroke-width: 1.5; stroke-dasharray: 4 3; }
    .work { fill: #e8a33d; stroke: Canvas; stroke-width: 2; }
    .point { fill: var(--primary-color, #03a9f4); stroke: Canvas; stroke-width: 2; }
    .point.active { fill: Canvas; stroke: var(--primary-color, #03a9f4); stroke-width: 3; }
    .hit { fill: transparent; cursor: grab; }
    .hit.active { cursor: grabbing; }
    .tip { fill: currentColor; font-size: 12px; font-weight: 600; }
    .msg { min-height: 1.2em; margin: 4px 4px 0; font-size: 13px; color: #d33; }
  `;

  class CurveEditor extends HTMLElement {
    constructor() {
      super();
      this.root = this.attachShadow({ mode: "open" });
      // Values sent to the board, shown until the board answers: id -> value
      this.sent = new Map();
      this.drag = null;
      this.width = 0;
      this.msgTimer = 0;
    }

    connectedCallback() {
      if (this.built) return;
      this.built = true;
      const style = document.createElement("style");
      style.textContent = STYLE;
      this.root.appendChild(style);
      const head = document.createElement("div");
      head.className = "head";
      const title = document.createElement("span");
      title.textContent = "Curve Editor";
      this.liveText = document.createElement("span");
      this.liveText.className = "live";
      head.append(title, this.liveText);
      const box = document.createElement("div");
      box.className = "box";
      this.svg = svgEl("svg", { role: "img", "aria-label": "Temperature curve" }, box);
      this.msg = document.createElement("div");
      this.msg.className = "msg";
      this.msg.setAttribute("role", "alert");
      box.appendChild(this.msg);
      this.root.append(head, box);

      this.svg.addEventListener("pointerdown", (ev) => this.guard(() => this.onDown(ev)));
      this.svg.addEventListener("pointermove", (ev) => this.guard(() => this.onMove(ev)));
      this.svg.addEventListener("pointerup", (ev) => this.guard(() => this.onUp(ev, true)));
      this.svg.addEventListener("pointercancel", (ev) => this.guard(() => this.onUp(ev, false)));
      new ResizeObserver(() => this.guard(() => this.render())).observe(this);
      this.render();
    }

    // Should the standard UI render its column anew, hang the editor back in
    disconnectedCallback() {
      if (!failed) setTimeout(() => !this.isConnected && !failed && startPlacing(), 0);
    }

    // Any error inside the editor ends in the fallback
    guard(fn) {
      try {
        fn();
      } catch (e) {
        fail(e);
      }
    }

    changed(id) {
      if (!this.built) return;
      if (CURVE_IDS.has(id)) this.sent.delete(id);
      this.render();
    }

    value(id) {
      if (this.sent.has(id)) return this.sent.get(id);
      const d = entities.get(id);
      return d ? num(d.value) : NaN;
    }

    // Value range and step of a group of entities, from their full events
    range(ids, fallbackMin, fallbackMax, fallbackStep) {
      const d = entities.get(ids[0]) || {};
      const min = num(d.min_value);
      const max = num(d.max_value);
      const step = num(d.step);
      return {
        min: Number.isFinite(min) ? min : fallbackMin,
        max: Number.isFinite(max) && max > min ? max : fallbackMax,
        step: Number.isFinite(step) && step > 0 ? step : fallbackStep,
        decimals: Number.isFinite(step) && step > 0 ? decimalsOf(d.step) : decimalsOf(fallbackStep),
        uom: d.uom || "",
      };
    }

    // Current point positions, with the dragged point at its drag position
    points() {
      const pts = [];
      for (let i = 0; i < POINTS; i++) {
        if (this.drag && this.drag.index === i) pts.push({ i, t: this.drag.t, s: this.drag.s });
        else pts.push({ i, t: this.value(TEMP_IDS[i]), s: this.value(SPEED_IDS[i]) });
      }
      return pts;
    }

    geometry() {
      const w = Math.max(240, Math.round(this.svg.getBoundingClientRect().width) || 600);
      const h = Math.round(Math.min(320, Math.max(200, w * 0.55)));
      const x = this.range(TEMP_IDS, 0, 60, 0.5);
      const y = this.range(SPEED_IDS, 0, 100, 1);
      const pw = w - PAD.left - PAD.right;
      const ph = h - PAD.top - PAD.bottom;
      return {
        w,
        h,
        x,
        y,
        px: (t) => PAD.left + ((t - x.min) / (x.max - x.min)) * pw,
        py: (s) => PAD.top + ph - ((s - y.min) / (y.max - y.min)) * ph,
        tx: (px) => x.min + ((px - PAD.left) / pw) * (x.max - x.min),
        sy: (py) => y.min + ((PAD.top + ph - py) / ph) * (y.max - y.min),
      };
    }

    render() {
      if (!this.built) return;
      const g = this.geometry();
      this.geo = g;
      const svg = this.svg;
      svg.setAttribute("viewBox", `0 0 ${g.w} ${g.h}`);
      svg.setAttribute("height", g.h);
      svg.replaceChildren();

      // Grid and labels
      const left = PAD.left;
      const right = g.w - PAD.right;
      const top = PAD.top;
      const bottom = g.h - PAD.bottom;
      const xStep = niceStep(g.x.max - g.x.min, Math.max(3, Math.floor((right - left) / 70)));
      const yStep = niceStep(g.y.max - g.y.min, Math.max(3, Math.floor((bottom - top) / 45)));
      const xDec = decimalsOf(xStep);
      const yDec = decimalsOf(yStep);
      for (let t = Math.ceil(g.x.min / xStep) * xStep; t <= g.x.max + 1e-9; t += xStep) {
        const px = g.px(t);
        svgEl("line", { class: "grid", x1: px, x2: px, y1: top, y2: bottom }, svg);
        svgEl("text", { class: "label", x: px, y: bottom + 16, "text-anchor": "middle" }, svg).textContent =
          t.toFixed(xDec);
      }
      for (let s = Math.ceil(g.y.min / yStep) * yStep; s <= g.y.max + 1e-9; s += yStep) {
        const py = g.py(s);
        svgEl("line", { class: "grid", x1: left, x2: right, y1: py, y2: py }, svg);
        svgEl("text", { class: "label", x: left - 6, y: py + 4, "text-anchor": "end" }, svg).textContent =
          s.toFixed(yDec);
      }
      svgEl("line", { class: "axis", x1: left, x2: right, y1: bottom, y2: bottom }, svg);
      svgEl("line", { class: "axis", x1: left, x2: left, y1: top, y2: bottom }, svg);
      svgEl("text", { class: "label", x: right, y: g.h - 2, "text-anchor": "end" }, svg).textContent =
        g.x.uom || "°C";
      svgEl("text", { class: "label", x: 4, y: top - 2 }, svg).textContent = g.y.uom || "%";

      // Curve: sorted by temperature, flat to both edges like the module
      const pts = this.points();
      const valid = pts.filter((p) => Number.isFinite(p.t) && Number.isFinite(p.s));
      const sorted = valid.slice().sort((a, b) => a.t - b.t);
      if (sorted.length) {
        const coords = [[left, g.py(sorted[0].s)]];
        for (const p of sorted) coords.push([g.px(p.t), g.py(p.s)]);
        coords.push([right, g.py(sorted[sorted.length - 1].s)]);
        svgEl("polyline", { class: "curve", points: coords.map((c) => c.join(",")).join(" ") }, svg);
      }

      // Live: temperature line and working point
      const temp = entities.get(TEMPERATURE_ID);
      const out = outputId ? entities.get(outputId) : null;
      const tv = temp ? num(temp.value) : NaN;
      const ov = out ? num(out.value) : NaN;
      if (Number.isFinite(tv)) {
        const px = g.px(Math.min(g.x.max, Math.max(g.x.min, tv)));
        svgEl("line", { class: "temp", x1: px, x2: px, y1: top, y2: bottom }, svg);
        if (Number.isFinite(ov)) svgEl("circle", { class: "work", cx: px, cy: g.py(ov), r: 5 }, svg);
      }
      this.liveText.textContent = Number.isFinite(tv)
        ? `${fmt(tv, 1)} ${g.x.uom || "°C"}${Number.isFinite(ov) ? ` → ${fmt(ov, 1)} %` : ""}`
        : "";

      // Points, the dragged one drawn last so it stays on top
      const order = valid.slice().sort((a, b) => (this.drag && a.i === this.drag.index) - (this.drag && b.i === this.drag.index));
      for (const p of order) {
        const active = this.drag && this.drag.index === p.i;
        const cx = g.px(p.t);
        const cy = g.py(p.s);
        svgEl("circle", { class: active ? "point active" : "point", cx, cy, r: active ? 8 : 7 }, svg);
        const hit = svgEl("circle", { class: active ? "hit active" : "hit", cx, cy, r: 20 }, svg);
        hit.dataset.index = p.i;
        if (active) {
          const tip = `${fmt(p.t, g.x.decimals)} ${g.x.uom || "°C"} · ${fmt(p.s, g.y.decimals)} ${g.y.uom || "%"}`;
          const ty = cy - 16 < top + 10 ? cy + 26 : cy - 16;
          const anchor = cx > right - 60 ? "end" : cx < left + 60 ? "start" : "middle";
          svgEl("text", { class: "tip", x: cx, y: ty, "text-anchor": anchor }, svg).textContent = tip;
        }
      }
    }

    snap(v, r) {
      const snapped = r.min + Math.round((v - r.min) / r.step) * r.step;
      return Number(Math.min(r.max, Math.max(r.min, snapped)).toFixed(r.decimals));
    }

    // Pointer position in viewBox units (the viewBox matches the pixel size)
    pos(ev) {
      const rect = this.svg.getBoundingClientRect();
      const scale = this.geo.w / rect.width;
      return { x: (ev.clientX - rect.left) * scale, y: (ev.clientY - rect.top) * scale };
    }

    onDown(ev) {
      const target = ev.target;
      if (!target || !target.dataset || target.dataset.index === undefined) return;
      const index = Number(target.dataset.index);
      const t = this.value(TEMP_IDS[index]);
      const s = this.value(SPEED_IDS[index]);
      if (!Number.isFinite(t) || !Number.isFinite(s)) return;
      ev.preventDefault();
      this.svg.setPointerCapture(ev.pointerId);
      this.drag = { index, pointerId: ev.pointerId, t, s, startT: t, startS: s };
      this.render();
    }

    onMove(ev) {
      if (!this.drag || ev.pointerId !== this.drag.pointerId) return;
      const p = this.pos(ev);
      const g = this.geo;
      const t = this.snap(g.tx(p.x), g.x);
      const s = this.snap(g.sy(p.y), g.y);
      if (t === this.drag.t && s === this.drag.s) return;
      this.drag.t = t;
      this.drag.s = s;
      this.render();
    }

    onUp(ev, commit) {
      if (!this.drag || ev.pointerId !== this.drag.pointerId) return;
      const d = this.drag;
      this.drag = null;
      if (this.svg.hasPointerCapture(ev.pointerId)) this.svg.releasePointerCapture(ev.pointerId);
      if (commit) {
        // Only what differs from the board's value
        if (d.t !== this.value(TEMP_IDS[d.index])) this.save(TEMP_IDS[d.index], d.t);
        if (d.s !== this.value(SPEED_IDS[d.index])) this.save(SPEED_IDS[d.index], d.s);
      }
      this.render();
    }

    save(id, v) {
      this.sent.set(id, v);
      const name = id.slice("number/".length);
      let base = window.location.pathname;
      if (base.endsWith("/")) base = base.slice(0, -1);
      const url = `${base}/number/${encodeURIComponent(name)}/set?value=${encodeURIComponent(v)}`;
      // Empty body: the browser sends Content-Length: 0
      fetch(url, { method: "POST", body: "" })
        .then((res) => {
          if (res.status !== 200) throw new Error(`HTTP ${res.status}`);
          // The board confirms with a state event; until then keep showing v
          const data = entities.get(id);
          if (data) data.value = String(v);
          this.sent.delete(id);
        })
        .catch((err) => {
          this.sent.delete(id);
          this.showMessage(`Could not save ${name} (${err.message}). The point is back at the board's value.`);
        })
        .finally(() => this.guard(() => this.render()));
    }

    showMessage(text) {
      this.msg.textContent = text;
      clearTimeout(this.msgTimer);
      this.msgTimer = setTimeout(() => {
        this.msg.textContent = "";
      }, 8000);
    }
  }

  // --- Start and placement ------------------------------------------------

  const place = () => {
    const app = document.querySelector("esp-app");
    const col = app && app.shadowRoot && app.shadowRoot.querySelector("#col_entities");
    if (col) {
      col.insertBefore(editor, col.firstChild);
      return true;
    }
    return false;
  };

  const startPlacing = () => {
    const began = Date.now();
    const tryPlace = () => {
      if (failed || editor.isConnected) return;
      try {
        if (place()) return;
        if (Date.now() - began < PLACE_TIMEOUT_MS) {
          setTimeout(tryPlace, 50);
          return;
        }
        // Not found in time: right behind <esp-app> in the light DOM
        const app = document.querySelector("esp-app");
        if (app) app.after(editor);
        else document.body.appendChild(editor);
      } catch (e) {
        fail(e);
      }
    };
    setTimeout(tryPlace, 0);
  };

  const start = () => {
    customElements.define("fc-curve-editor", CurveEditor);
    editor = document.createElement("fc-curve-editor");
    startPlacing();
  };

  try {
    start();
  } catch (e) {
    fail(e);
  }
})();
