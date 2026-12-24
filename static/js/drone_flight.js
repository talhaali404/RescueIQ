/* Drone flight model (pure math, no DOM): runs in the browser and in Node tests.
 * Units: metres, seconds, degrees. Heading 0 = north, 90 = east.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.DroneFlight = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const M_PER_DEG = 111320;
  const rad = d => d * Math.PI / 180;
  const deg = r => r * 180 / Math.PI;
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  function offset(lat, lng, eastM, northM) {
    return {
      lat: lat + northM / M_PER_DEG,
      lng: lng + eastM / (M_PER_DEG * Math.cos(rad(lat)))
    };
  }
  function delta(a, b) {            // metres east/north from a to b
    return {
      east: (b.lng - a.lng) * M_PER_DEG * Math.cos(rad(a.lat)),
      north: (b.lat - a.lat) * M_PER_DEG
    };
  }
  function distance(a, b) { const d = delta(a, b); return Math.hypot(d.east, d.north); }
  function angleDiff(a, b) { return ((b - a + 540) % 360) - 180; }

  const DEFAULTS = {
    maxSpeed: 14,        // m/s (about 50 km/h, typical survey quadcopter)
    accel: 3.2,          // m/s^2
    decel: 4.5,
    turnRate: 110,       // deg/s
    cruiseAlt: 60,       // m
    climbRate: 3.5,      // m/s
    descendRate: 2.5
  };

  function create(lat, lng, heading) {
    return { lat, lng, alt: 0, heading: heading || 0, speed: 0, roll: 0,
      mode: 'landed', target: null, arrived: false, distanceFlown: 0 };
  }

  /* Advance one drone by dt seconds. Modes:
   * landed -> takeoff -> hover/enroute -> landing -> landed */
  function step(d, dt, opts) {
    const o = Object.assign({}, DEFAULTS, opts || {});
    dt = Math.min(dt, 0.25);                       // never jump after a tab was hidden

    if (d.mode === 'takeoff') {
      d.alt = Math.min(o.cruiseAlt, d.alt + o.climbRate * dt);
      if (d.alt >= o.cruiseAlt) d.mode = 'hover';
    } else if (d.mode === 'landing') {
      d.speed = Math.max(0, d.speed - o.decel * dt);
      d.alt = Math.max(0, d.alt - o.descendRate * dt);
      if (d.alt === 0 && d.speed === 0) d.mode = 'landed';
    }

    let turnDelta = 0;
    if (d.mode === 'enroute' && d.target) {
      const v = delta(d, d.target), dist = Math.hypot(v.east, v.north);
      d.arrived = false;
      if (dist < 1.5) {
        d.mode = 'hover'; d.arrived = true;      // speed bleeds off in hover
      } else {
        const want = deg(Math.atan2(v.east, v.north));
        const diff = angleDiff(d.heading, want);
        turnDelta = clamp(diff, -o.turnRate * dt, o.turnRate * dt);
        d.heading = (d.heading + turnDelta + 360) % 360;

        const brake = (d.speed * d.speed) / (2 * o.decel) + 1.5;     // stopping distance
        let wanted = dist <= brake ? Math.max(1.5, Math.sqrt(2 * o.decel * Math.max(0, dist - 1))) : o.maxSpeed;
        if (Math.abs(diff) > 50) wanted = Math.min(wanted, 3);        // slow down for sharp turns
        wanted = Math.min(wanted, o.maxSpeed);
        d.speed += clamp(wanted - d.speed, -o.decel * dt, o.accel * dt);

        const travel = Math.min(d.speed * dt, dist);
        const p = offset(d.lat, d.lng, Math.sin(rad(d.heading)) * travel, Math.cos(rad(d.heading)) * travel);
        d.lat = p.lat; d.lng = p.lng; d.distanceFlown += travel;
      }
    } else if (d.mode === 'hover') {
      d.speed = Math.max(0, d.speed - o.decel * dt);
    }

    // banking follows turning and acceleration (visual only)
    const targetRoll = clamp(turnDelta / Math.max(dt, 1e-3) * 0.12, -25, 25);
    d.roll += (targetRoll - d.roll) * Math.min(1, dt * 6);
    return d;
  }

  function takeoff(d) { if (d.mode === 'landed') d.mode = 'takeoff'; }
  function flyTo(d, lat, lng) { d.target = { lat, lng }; d.mode = 'enroute'; d.arrived = false; }
  function land(d) { d.mode = 'landing'; d.target = null; }

  /* Boustrophedon ("lawn-mower") search pattern, the standard SAR survey.
   * The area is split into N vertical strips, one per drone. */
  function lawnmower(center, radiusM, spacingM, droneIndex, droneCount, margin) {
    const R = radiusM - (margin == null ? 20 : margin);
    const stripW = (2 * R) / droneCount;
    const x0 = -R + stripW * droneIndex;
    const lines = Math.max(1, Math.ceil(stripW / spacingM));
    const out = [];
    for (let i = 0; i < lines; i++) {
      const x = x0 + stripW * (i + 0.5) / lines;
      const half = Math.sqrt(Math.max(0, R * R - x * x));
      if (half < 5) continue;
      const pts = [];
      const n = Math.max(1, Math.ceil((2 * half) / spacingM));
      for (let j = 0; j <= n; j++) pts.push(-half + (2 * half) * j / n);
      if (i % 2) pts.reverse();
      pts.forEach(y => out.push(offset(center.lat, center.lng, x, y)));
    }
    return out;
  }

  /* Battery cost of one waypoint: take-off/hover overhead + distance flown. */
  function batteryCost(distM) { return Math.min(15, Math.max(2, Math.round(1.5 + distM / 90))); }

  return { DEFAULTS, create, step, takeoff, flyTo, land, lawnmower, batteryCost,
    offset, delta, distance, angleDiff };
});
