/* RescueIQ simulation sound engine.
 * Every sound is synthesized with the Web Audio API (no audio files, nothing
 * to download, no licensing issues). Browsers only allow sound after a click,
 * so the context starts on the first user gesture.
 */
(function (root) {
  'use strict';

  const STORE = 'rescueiq-sound';
  let ctx = null, master = null, enabled = true, volume = 0.6;
  const active = new Map();          // name -> { stop() }
  const noiseCache = {};

  try {
    const saved = JSON.parse(root.localStorage.getItem(STORE) || '{}');
    if (typeof saved.enabled === 'boolean') enabled = saved.enabled;
    if (typeof saved.volume === 'number') volume = Math.min(1, Math.max(0, saved.volume));
  } catch (e) { /* storage unavailable: use defaults */ }

  function persist() {
    try { root.localStorage.setItem(STORE, JSON.stringify({ enabled, volume })); } catch (e) { /* ignore */ }
  }

  function ensure() {
    if (!ctx) {
      const AC = root.AudioContext || root.webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
      const comp = ctx.createDynamicsCompressor();
      master = ctx.createGain();
      master.gain.value = enabled ? volume : 0;
      master.connect(comp);
      comp.connect(ctx.destination);
    }
    if (ctx.state === 'suspended' && ctx.resume) ctx.resume();
    return ctx;
  }

  function noiseBuffer(kind) {
    if (noiseCache[kind]) return noiseCache[kind];
    const len = ctx.sampleRate * 4;
    const buf = ctx.createBuffer(1, len, ctx.sampleRate);
    const data = buf.getChannelData(0);
    let last = 0;
    for (let i = 0; i < len; i++) {
      const white = Math.random() * 2 - 1;
      if (kind === 'brown') { last = (last + 0.02 * white) / 1.02; data[i] = last * 3.5; }
      else data[i] = white;
    }
    return (noiseCache[kind] = buf);
  }

  const rand = (a, b) => a + Math.random() * (b - a);

  function loopNoise(kind) {
    const s = ctx.createBufferSource();
    s.buffer = noiseBuffer(kind);
    s.loop = true;
    s.start();
    return s;
  }

  function gain(v, dest) {
    const g = ctx.createGain();
    g.gain.value = v;
    g.connect(dest);
    return g;
  }

  function filter(type, freq, q, dest) {
    const f = ctx.createBiquadFilter();
    f.type = type; f.frequency.value = freq; if (q) f.Q.value = q;
    f.connect(dest);
    return f;
  }

  function osc(type, freq, dest) {
    const o = ctx.createOscillator();
    o.type = type; o.frequency.value = freq;
    o.connect(dest); o.start();
    return o;
  }

  // A slow oscillator that moves any AudioParam around its current value.
  function lfo(freq, depth, param) {
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.frequency.value = freq; g.gain.value = depth;
    o.connect(g); g.connect(param); o.start();
    return o;
  }

  function burst(kind, dur, vol, filterType, freq, q, dest, when) {
    const t = when || ctx.currentTime;
    const s = ctx.createBufferSource();
    s.buffer = noiseBuffer(kind);
    const g = ctx.createGain();
    g.gain.setValueAtTime(vol, t);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    const f = filter(filterType, freq, q, g);
    s.connect(f); g.connect(dest);
    s.start(t, Math.random() * 3, dur + 0.05);
  }

  function tone(type, f0, f1, dur, vol, dest, when) {
    const t = when || ctx.currentTime;
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.type = type;
    o.frequency.setValueAtTime(f0, t);
    o.frequency.exponentialRampToValueAtTime(Math.max(1, f1), t + dur);
    g.gain.setValueAtTime(vol, t);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g); g.connect(dest);
    o.start(t); o.stop(t + dur + 0.05);
  }

  // Bundle of nodes + timers that can be faded out together.
  function voice(name) {
    const bus = gain(0.0001, master);
    const nodes = [], timers = [];
    const v = {
      bus,
      track(n) { nodes.push(n); return n; },
      every(fn, min, max) {
        let id;
        const loop = () => { fn(); id = setTimeout(loop, rand(min, max)); timers.push(id); };
        id = setTimeout(loop, rand(min, max)); timers.push(id);
      },
      after(fn, ms) { timers.push(setTimeout(fn, ms)); },
      fadeIn(sec) {
        bus.gain.setValueAtTime(0.0001, ctx.currentTime);
        bus.gain.linearRampToValueAtTime(1, ctx.currentTime + sec);
      },
      stop(fade) {
        const f = fade == null ? 0.6 : fade;
        timers.forEach(clearTimeout);
        const t = ctx.currentTime;
        bus.gain.cancelScheduledValues(t);
        bus.gain.setValueAtTime(bus.gain.value, t);
        bus.gain.linearRampToValueAtTime(0.0001, t + f);
        setTimeout(() => {
          nodes.forEach(n => { try { n.stop(); } catch (e) { /* already stopped */ } });
          try { bus.disconnect(); } catch (e) { /* ignore */ }
        }, f * 1000 + 100);
      }
    };
    v.name = name;
    return v;
  }

  function siren(v, type, level) {
    const o = v.track(ctx.createOscillator());
    o.type = type === 'police' ? 'sawtooth' : 'square';
    const g = gain(level, v.bus);
    const f = filter('lowpass', 2400, 0.7, g);
    o.connect(f); o.start();
    const step = type === 'ambulance' ? 0.55 : 0;
    const tick = () => {
      const t = ctx.currentTime;
      if (type === 'ambulance') {           // two-tone "hi-lo"
        for (let i = 0; i < 40; i++) o.frequency.setValueAtTime(i % 2 ? 640 : 860, t + i * step);
      } else if (type === 'fire') {          // slow wail
        for (let i = 0; i < 12; i++) {
          o.frequency.setValueAtTime(600, t + i * 3);
          o.frequency.linearRampToValueAtTime(1050, t + i * 3 + 1.5);
          o.frequency.linearRampToValueAtTime(600, t + i * 3 + 3);
        }
      } else {                               // police yelp
        for (let i = 0; i < 60; i++) {
          o.frequency.setValueAtTime(700, t + i * 0.9);
          o.frequency.linearRampToValueAtTime(1500, t + i * 0.9 + 0.45);
          o.frequency.linearRampToValueAtTime(700, t + i * 0.9 + 0.9);
        }
      }
    };
    tick();
    return g;
  }

  const builders = {
    flood(v) {
      const rush = v.track(loopNoise('brown'));
      const lp = filter('lowpass', 700, 0.5, gain(1.1, v.bus));
      rush.connect(lp);
      v.track(lfo(0.17, 260, lp.frequency));
      const hiss = v.track(loopNoise('white'));
      hiss.connect(filter('bandpass', 1900, 0.6, gain(0.10, v.bus)));
      v.every(() => tone('sine', rand(180, 260), rand(380, 620), rand(0.08, 0.18), rand(0.06, 0.14), v.bus), 250, 900);
      v.every(() => burst('white', 0.5, 0.05, 'bandpass', rand(900, 2600), 1, v.bus), 600, 1800);
    },

    earthquake(v) {
      const sub = v.track(osc('sine', 33, gain(0.9, v.bus)));
      v.track(lfo(2.3, 6, sub.frequency));
      const rumbleGain = gain(1.2, v.bus);
      const rumble = v.track(loopNoise('brown'));
      rumble.connect(filter('lowpass', 150, 0.7, rumbleGain));
      v.track(lfo(3.1, 0.5, rumbleGain.gain));
      v.every(() => {                               // structure creaks
        tone('sawtooth', rand(110, 180), rand(50, 80), rand(0.4, 0.9), 0.05, filter('bandpass', rand(300, 900), 9, v.bus));
      }, 700, 2200);
      v.every(() => burst('white', 0.35, 0.12, 'highpass', 2500, 0.7, v.bus), 150, 700);   // debris rattle
      v.every(() => burst('brown', 0.9, 0.5, 'lowpass', 220, 0.7, v.bus), 2500, 6000);     // heavy jolts
    },

    fire(v) {
      const roar = v.track(loopNoise('brown'));
      const roarGain = gain(0.9, v.bus);
      roar.connect(filter('bandpass', 420, 0.5, roarGain));
      v.track(lfo(0.4, 0.3, roarGain.gain));
      const whoosh = v.track(loopNoise('white'));
      whoosh.connect(filter('highpass', 3200, 0.5, gain(0.035, v.bus)));
      v.every(() => burst('white', rand(0.008, 0.03), rand(0.15, 0.5), 'bandpass', rand(1400, 6500), 2, v.bus), 25, 110);
      v.every(() => {                               // bigger pops
        burst('white', 0.09, 0.45, 'lowpass', rand(500, 1100), 1, v.bus);
        tone('sine', rand(160, 240), 60, 0.12, 0.25, v.bus);
      }, 1100, 3600);
      v.after(() => siren(v, 'fire', 0.035), 6000);
    },

    landslide(v) {
      const rumbleGain = gain(0.0001, v.bus);
      rumbleGain.gain.linearRampToValueAtTime(1.3, ctx.currentTime + 4);
      const r = v.track(loopNoise('brown'));
      const lp = filter('lowpass', 120, 0.8, rumbleGain);
      r.connect(lp);
      lp.frequency.linearRampToValueAtTime(520, ctx.currentTime + 6);
      v.every(() => {                               // rock impacts
        tone('sine', rand(90, 140), 35, rand(0.15, 0.35), rand(0.3, 0.7), v.bus);
        burst('white', 0.12, rand(0.15, 0.4), 'bandpass', rand(400, 1800), 1.2, v.bus);
      }, 90, 420);
      v.every(() => burst('brown', 1.2, 0.7, 'lowpass', 300, 0.7, v.bus), 1800, 4200);
    },

    collapse(v) {
      tone('sine', 70, 22, 2.4, 1.0, v.bus);                                  // main boom
      burst('brown', 2.8, 1.2, 'lowpass', 400, 0.7, v.bus);
      burst('white', 0.5, 0.6, 'lowpass', 3000, 0.7, v.bus);
      const r = v.track(loopNoise('brown'));
      const g = gain(0.0001, v.bus);
      g.gain.linearRampToValueAtTime(0.9, ctx.currentTime + 0.6);
      g.gain.linearRampToValueAtTime(0.25, ctx.currentTime + 7);
      r.connect(filter('lowpass', 200, 0.7, g));
      v.every(() => {                                // falling concrete
        burst('white', 0.18, rand(0.2, 0.55), 'bandpass', rand(250, 1400), 1.1, v.bus);
        tone('sine', rand(70, 120), 30, 0.2, 0.3, v.bus);
      }, 80, 380);
      const dust = v.track(loopNoise('white'));
      dust.connect(filter('highpass', 4500, 0.5, gain(0.03, v.bus)));
      v.after(() => siren(v, 'ambulance', 0.03), 9000);
    },

    accident(v) {
      const t = ctx.currentTime;
      // tyre screech, then the crash at 1.65 s (matches the 3D animation)
      const sq = ctx.createBufferSource();
      sq.buffer = noiseBuffer('white');
      sq.loop = true;
      const bp = ctx.createBiquadFilter();
      bp.type = 'bandpass'; bp.Q.value = 14;
      bp.frequency.setValueAtTime(1400, t);
      bp.frequency.linearRampToValueAtTime(2300, t + 1.6);
      const sg = ctx.createGain();
      sg.gain.setValueAtTime(0.0001, t);
      sg.gain.linearRampToValueAtTime(0.32, t + 0.25);
      sg.gain.setValueAtTime(0.32, t + 1.55);
      sg.gain.linearRampToValueAtTime(0.0001, t + 1.7);
      sq.connect(bp); bp.connect(sg); sg.connect(v.bus);
      sq.start(t); sq.stop(t + 1.8);

      const hit = t + 1.65;
      tone('sine', 140, 38, 0.55, 1.0, v.bus, hit);                          // impact thud
      burst('white', 0.4, 0.9, 'lowpass', 3200, 0.7, v.bus, hit);            // crunch body
      for (let i = 0; i < 5; i++) {                                           // bending metal
        tone(i % 2 ? 'square' : 'sawtooth', rand(180, 420), rand(90, 200), rand(0.25, 0.6), 0.12,
          filter('bandpass', rand(700, 2400), 6, v.bus), hit + i * 0.03);
      }
      for (let i = 0; i < 34; i++) {                                          // glass
        tone('sine', rand(3200, 9000), rand(2500, 7000), rand(0.03, 0.09), rand(0.03, 0.09), v.bus, hit + 0.03 + Math.random() * 0.9);
      }
      for (let i = 0; i < 7; i++) {                                           // debris skitter
        burst('white', 0.07, 0.25, 'bandpass', rand(1000, 3500), 2, v.bus, hit + 0.5 + i * rand(0.08, 0.25));
      }
      // stuck horn after the crash
      const horn = gain(0.0001, v.bus);
      horn.gain.setValueAtTime(0.0001, hit + 0.5);
      horn.gain.linearRampToValueAtTime(0.07, hit + 0.6);
      horn.gain.setValueAtTime(0.07, hit + 3.6);
      horn.gain.linearRampToValueAtTime(0.0001, hit + 3.7);
      const lp = filter('lowpass', 1800, 0.7, horn);
      [415, 520].forEach(f => { const o = v.track(ctx.createOscillator()); o.type = 'square'; o.frequency.value = f; o.connect(lp); o.start(); });
      v.after(() => { siren(v, 'ambulance', 0.045); }, 7000);
      v.after(() => { siren(v, 'police', 0.03); }, 10500);
    },

    security(v) {
      const lp = filter('lowpass', 2500, 0.8, v.bus);
      v.every(() => {
        tone('square', 880, 880, 0.18, 0.05, lp);
        tone('square', 660, 660, 0.18, 0.05, lp, ctx.currentTime + 0.3);
      }, 1600, 1600);
      v.every(() => tone('sine', 1250, 1250, 0.9, 0.14, v.bus), 1500, 1500);   // radar ping
      v.after(() => siren(v, 'police', 0.035), 2500);
    }
  };

  // ----- continuous drone rotor sound (speed-reactive) -----
  let rotor = null;
  function rotorStart() {
    if (rotor || !ensure()) return;
    const v = voice('rotor');
    const outGain = gain(0.06, v.bus);
    const out = filter('lowpass', 1500, 0.7, outGain);
    const main = v.track(ctx.createOscillator()); main.type = 'sawtooth'; main.frequency.value = 80;
    const second = v.track(ctx.createOscillator()); second.type = 'triangle'; second.frequency.value = 121;
    const chop = gain(0.6, out);                       // blade-pass flutter
    const trem = v.track(ctx.createOscillator()); trem.frequency.value = 34;
    const tremDepth = gain(0.28, chop.gain); trem.connect(tremDepth);
    main.connect(chop); second.connect(chop);
    main.start(); second.start(); trem.start();
    const air = v.track(loopNoise('white'));
    const airGain = gain(0.03, v.bus);
    air.connect(filter('highpass', 2600, 0.5, airGain));
    v.fadeIn(1.2);
    rotor = { v, main, second, trem, airGain, outGain };
  }
  function rotorSet(speedNorm, count) {
    if (!rotor || !ctx) return;
    const s = Math.min(1, Math.max(0, speedNorm)), t = ctx.currentTime;
    const n = Math.min(4, Math.max(1, count || 1));
    rotor.main.frequency.setTargetAtTime(78 + s * 70, t, 0.25);
    rotor.second.frequency.setTargetAtTime(118 + s * 100, t, 0.25);
    rotor.trem.frequency.setTargetAtTime(30 + s * 40, t, 0.25);
    rotor.airGain.gain.setTargetAtTime(0.03 + s * 0.06, t, 0.3);
    rotor.outGain.gain.setTargetAtTime((0.05 + s * 0.05) * (0.7 + 0.15 * n), t, 0.3);
  }
  function rotorStop() {
    if (!rotor) return;
    rotor.v.stop(1.2);
    rotor = null;
  }

  const beeps = {
    detect(dest) { const t = ctx.currentTime; tone('sine', 880, 880, 0.11, 0.25, dest, t); tone('sine', 1320, 1320, 0.16, 0.25, dest, t + 0.13); },
    warning(dest) { const t = ctx.currentTime; for (let i = 0; i < 3; i++) tone('square', 520, 520, 0.14, 0.12, dest, t + i * 0.22); },
    deploy(dest) { const t = ctx.currentTime; tone('sine', 400, 800, 0.35, 0.2, dest, t); },
    land(dest) { const t = ctx.currentTime; tone('sine', 700, 350, 0.4, 0.2, dest, t); }
  };

  const api = {
    play(name) {
      if (!builders[name] || !ensure()) return;
      if (active.has(name)) api.stop(name, 0.1);
      const v = voice(name);
      builders[name](v);
      v.fadeIn(name === 'accident' ? 0.02 : 1.0);
      active.set(name, v);
    },
    stop(name, fade) {
      const v = active.get(name);
      if (v && ctx) { v.stop(fade); active.delete(name); }
    },
    stopAll(fade) {
      Array.from(active.keys()).forEach(n => api.stop(n, fade));
    },
    beep(kind) { if (ensure() && beeps[kind]) beeps[kind](master); },
    rotorStart, rotorSet, rotorStop,
    setEnabled(on) {
      enabled = !!on; persist();
      if (master) master.gain.setTargetAtTime(enabled ? volume : 0, ctx.currentTime, 0.05);
      sync();
    },
    setVolume(v) {
      volume = Math.min(1, Math.max(0, +v || 0)); persist();
      if (master && enabled) master.gain.setTargetAtTime(volume, ctx.currentTime, 0.05);
    },
    isEnabled() { return enabled; },
    unlock() { ensure(); }
  };

  // ----- small on-screen control -----
  let btn = null, slider = null;
  function sync() { if (btn) { btn.textContent = enabled ? '🔊 Sound on' : '🔇 Sound off'; btn.setAttribute('aria-pressed', String(enabled)); } }
  function buildControl() {
    if (!root.document || btn) return;
    const css = root.document.createElement('style');
    css.textContent = '.riq-sound{position:fixed;left:14px;bottom:14px;z-index:9999;display:flex;gap:8px;align-items:center;' +
      'background:rgba(11,20,30,.88);color:#e8f1f8;border:1px solid rgba(120,190,230,.35);border-radius:999px;padding:6px 12px;font:600 13px system-ui,sans-serif}' +
      '.riq-sound button{background:none;border:0;color:inherit;font:inherit;cursor:pointer}' +
      '.riq-sound input{width:84px;accent-color:#4dbed0}';
    root.document.head.appendChild(css);
    const box = root.document.createElement('div');
    box.className = 'riq-sound';
    btn = root.document.createElement('button');
    btn.type = 'button';
    btn.addEventListener('click', () => { ensure(); api.setEnabled(!enabled); });
    slider = root.document.createElement('input');
    slider.type = 'range'; slider.min = 0; slider.max = 1; slider.step = 0.05; slider.value = volume;
    slider.setAttribute('aria-label', 'Simulation volume');
    slider.addEventListener('input', () => { ensure(); api.setVolume(slider.value); });
    box.appendChild(btn); box.appendChild(slider);
    root.document.body.appendChild(box);
    sync();
    root.document.addEventListener('click', ensure, { once: true });   // first gesture unlocks audio
  }
  if (root.document) {
    if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', buildControl);
    else buildControl();
  }

  root.RescueAudio = api;
})(typeof window !== 'undefined' ? window : globalThis);
