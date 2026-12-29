// Runs every sound in static/js/sim_audio.js against a fake Web Audio API and fake timers.
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert');
let now = 0, nextId = 1; const timers = new Map();
const fakeSetTimeout = (fn, ms) => { const id = nextId++; timers.set(id, { at: now + ms, fn }); return id; };
const advance = ms => { const end = now + ms; for (;;) {
  const due = [...timers.entries()].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
  if (!due) break; now = due[1].at; timers.delete(due[0]); due[1].fn(); } now = end; };
const created = { osc: 0, noise: 0, nodes: 0 };
class Param { constructor(v = 0) { this.value = v; } setValueAtTime() { return this; } linearRampToValueAtTime() { return this; }
  exponentialRampToValueAtTime(v) { assert(v > 0, 'exponential ramp target must be > 0'); return this; }
  setTargetAtTime() { return this; } cancelScheduledValues() { return this; } }
class Node { constructor(kind) { created.nodes++; this.kind = kind; this.gain = new Param(1); this.frequency = new Param(440); this.Q = new Param(1); this.detune = new Param(0); }
  connect(d) { assert(d, 'connect needs a destination'); return d; } disconnect() {} start() { if (this.kind === 'osc') created.osc++; if (this.kind === 'src') created.noise++; } stop() {} }
class Ctx { constructor() { this.sampleRate = 8000; this.state = 'running'; this.destination = new Node('dest'); }
  get currentTime() { return now / 1000; } resume() {}
  createGain() { return new Node('gain'); } createOscillator() { return new Node('osc'); } createBiquadFilter() { return new Node('filter'); }
  createDynamicsCompressor() { return new Node('comp'); } createBufferSource() { return new Node('src'); }
  createBuffer(c, n) { return { getChannelData: () => new Float32Array(n) }; } }
const store = {};
const context = vm.createContext({ console, Math, JSON, Float32Array, setTimeout: fakeSetTimeout, clearTimeout: id => timers.delete(id),
  localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; } } });
context.window = context; context.AudioContext = Ctx;
vm.runInContext(fs.readFileSync(path.join(__dirname, '../../static/js/sim_audio.js'), 'utf8'), context);
const A = context.RescueAudio;
for (const name of ['flood', 'earthquake', 'fire', 'landslide', 'collapse', 'accident', 'security']) {
  const before = { ...created };
  A.play(name); advance(20000); A.stop(name); advance(2000);
  console.log(name.padEnd(10), 'ok  (+' + (created.nodes - before.nodes) + ' nodes)');
}
A.rotorStart(); A.rotorSet(0.5, 2); A.rotorSet(1, 4); A.rotorStop(); advance(2000);
['detect', 'warning', 'deploy', 'land'].forEach(b => A.beep(b));
A.setVolume(0.3); A.setEnabled(false); assert.strictEqual(A.isEnabled(), true, 'sound remains always enabled');
A.setEnabled(true); assert.strictEqual(A.isEnabled(), true, 'sound stays enabled');
assert.strictEqual(store['rescueiq-sound'], undefined, 'no sound preference is persisted');
A.play('fire'); A.play('fire'); A.stopAll(); advance(2000);
assert.strictEqual(timers.size, 0, 'no timers left running after stopAll: ' + timers.size);
A.play('nonexistent');
console.log('audio smoke test OK');
