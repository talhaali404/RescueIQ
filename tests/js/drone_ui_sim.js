// Runs the real static/js/drone.js against a live RescueIQ server with stub map/DOM.
// Env: BASE_URL, COOKIE, CSRF. Prints a JSON result; exits 1 on failure.
const fs = require('fs'), path = require('path'), vm = require('vm');
const ROOT = path.resolve(__dirname, '..', '..');
const { BASE_URL, COOKIE, CSRF } = process.env;
const RADIUS = Number(process.env.RADIUS || 300);

class Style { constructor() { this.s = {}; } }
const fakeEl = () => ({ style: {}, classList: { toggle() {} }, firstChild: { style: {} },
  querySelector: () => ({ style: {} }) });
class Layer {
  constructor(kind, a, b) { this.kind = kind; this.latlng = Array.isArray(a) ? { lat: a[0], lng: a[1] } : a; this.opts = b || {}; this.el = fakeEl(); }
  addTo(target) { (target.layers || (target.layers = [])).push(this); return this; }
  bindPopup() { return this; } openPopup() { return this; }
  setLatLng(p) { this.latlng = Array.isArray(p) ? { lat: p[0], lng: p[1] } : p; return this; }
  getLatLng() { return this.latlng; } setLatLngs(l) { this.points = l; return this; }
  setStyle() { return this; } setRadius() { return this; } setIcon() { return this; }
  getElement() { return this.el; } getBounds() { return {}; }
}
const elements = {};
const defaults = { missionTitle: 'UI sim', disaster: 'Flood', lat: '25.396', lng: '68.3578', radius: String(RADIUS), simSpeed: '10' };
const $el = id => elements[id] || (elements[id] = {
  id, value: defaults[id] || '', textContent: '', innerHTML: '', disabled: false, listeners: {},
  addEventListener(t, f) { this.listeners[t] = f; }
});

let fakeNow = 0, rafCb = null;
const ctx = vm.createContext({
  console, setTimeout, clearTimeout, setInterval, clearInterval, Promise, Math, Number, String, Object, JSON, Array,
  performance: { now: () => fakeNow },
  requestAnimationFrame: cb => { rafCb = cb; },
  document: { getElementById: $el, querySelector: sel => sel.includes('csrf') ? { content: CSRF } : null },
  fetch: (url, o = {}) => fetch(BASE_URL + url, { ...o, headers: { ...(o.headers || {}), Cookie: COOKIE } }),
  L: {
    map: () => { const m = new Layer('map'); m.setView = () => m; m.on = () => m; m.fitBounds = () => m; m.hasLayer = () => true; m.removeLayer = () => {}; return m; },
    tileLayer: () => new Layer('tile'),
    marker: (p, o) => new Layer('marker', p, o), polyline: (p, o) => new Layer('line', p, o),
    circle: (p, o) => new Layer('circle', p, o), divIcon: o => o,
    layerGroup: () => { const g = new Layer('group'); g.clearLayers = () => { g.layers = []; }; return g; }
  }
});
ctx.window = ctx; ctx.self = ctx;
for (const f of ['drone_flight.js', 'drone.js']) vm.runInContext(fs.readFileSync(path.join(ROOT, 'static/js', f), 'utf8'), ctx, { filename: f });

const sleep = ms => new Promise(r => setTimeout(r, ms));
async function until(pred, ms, label) {
  const end = Date.now() + ms;
  while (!pred()) { if (Date.now() > end) throw new Error('timeout waiting for ' + label); await sleep(10); }
}
(async () => {
  // drive animation frames faster than real time (0.1 s of simulated clock per 5 ms)
  const driver = setInterval(() => { fakeNow += 100; if (rafCb) { const cb = rafCb; rafCb = null; cb(fakeNow); } }, 5);
  const out = { radius: RADIUS };
  try {
    await sleep(300);
    await $el('deployBtn').listeners.click();
    await until(() => String($el('activeDrones').textContent) === '2', 8000, 'mission render');
    await sleep(500);
    out.takeoff_message = $el('message').textContent;
    $el('autoBtn').listeners.click();
    const t0 = Date.now();
    await until(() => /Auto search complete/.test($el('message').textContent), 150000, 'auto search to finish');
    out.seconds = (Date.now() - t0) / 1000;
    out.final_message = $el('message').textContent;
    await sleep(2500);                              // let return-to-base finish
    const history = await (await fetch(BASE_URL + '/api/drone/history', { headers: { Cookie: COOKIE } })).json();
    const latest = history.missions && history.missions[0];
    if (!latest) throw new Error('Completed mission was not saved to history');
    const state = await (await fetch(BASE_URL + '/api/drone/mission?mission_id=' + latest.id, {
      headers: { Cookie: COOKIE }
    })).json();
    const m = state.mission;
    if (!m) throw new Error('Saved mission details could not be loaded');
    out.found = m.found; out.total = m.total_victims;
    out.drones = m.drones.map(d => ({ name: d.name, battery: d.battery, status: d.status, coverage: d.coverage }));
    const minFound = Number(process.env.MIN_FOUND_SHARE || 0.6);
    const ok = m.drones.every(d => d.battery < 100 && d.battery > 0) && m.found >= Math.ceil(m.total_victims * minFound);
    out.passed = ok && m.drones.every(d => d.status === 'Landed');
  } catch (e) { out.error = String(e.stack || e); out.message = $el('message').textContent; out.passed = false; }
  clearInterval(driver);
  console.log(JSON.stringify(out, null, 1));
  process.exit(out.passed ? 0 : 1);
})();
