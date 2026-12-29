
(() => {
 const $ = id => document.getElementById(id);
 const F = window.DroneFlight;
 const audio = window.RescueAudio || { play() {}, stop() {}, stopAll() {}, beep() {}, rotorStart() {}, rotorSet() {}, rotorStop() {} };
 const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
 }[ch]));

 const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';
 const api = async (url, options = {}) => {
  const r = await fetch(url, {
   ...options,
   headers: {
    'Content-Type': 'application/json',
    'X-CSRFToken': csrfToken,
    ...(options.headers || {})
   }
  });
  const d = await r.json();
  if (!r.ok || d.success === false) {
   throw new Error(d.message || 'Request failed');
  }
  return d;
 };

 const SENSOR_RANGE_M = 90;        // must match the server's detection radius
 const RESERVE_BATTERY = 20;       // return home at or below this level
 const COLORS = ['#4dd2e4', '#ffb454', '#9be564', '#ff7aa8'];

 const map = L.map('droneMap', { attributionControl:false }).setView([25.3960, 68.3578], 14);
 L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19,
  attribution: ''
 }).addTo(map);
 const resizeDroneMap=()=>{if(typeof map.invalidateSize==='function')map.invalidateSize({pan:false});};
 requestAnimationFrame(()=>requestAnimationFrame(resizeDroneMap));
 if(typeof window.addEventListener==='function'){
  window.addEventListener('load',resizeDroneMap,{once:true});
  window.addEventListener('resize',resizeDroneMap,{passive:true});
 }
 setTimeout(resizeDroneMap,500);
 setTimeout(resizeDroneMap,1500);

 let mission = null;
 let victimMarkers = {};
 let centerMarker = null;
 let radiusCircle = null;
 let selectedDrone = 0;
 let waypoint = null;
 let scanStep = 0;
 let flights = {};                 // drone id -> flight record
 let coverageLayer = L.layerGroup().addTo(map);
 let auto = false;
 let runId = 0;                    // changes whenever a mission ends, to cancel old async work

 const icon = (cls, txt) => L.divIcon({
  className: cls, html: txt, iconSize: [28, 28], iconAnchor: [14, 14]
 });

 // Top-down quadcopter. Rotors spin with CSS; the body is rotated to the heading.
 const droneSvg = color => `
  <div class="drone-sim"><div class="drone-body">
   <svg viewBox="0 0 64 64" width="46" height="46" aria-hidden="true">
    <g stroke="#0b1520" stroke-width="2.4" stroke-linecap="round">
     <line x1="32" y1="32" x2="12" y2="12"/><line x1="32" y1="32" x2="52" y2="12"/>
     <line x1="32" y1="32" x2="12" y2="52"/><line x1="32" y1="32" x2="52" y2="52"/>
    </g>
    <g class="rotors" fill="rgba(210,230,245,.28)" stroke="${color}" stroke-width="1.2">
     <circle cx="12" cy="12" r="9"/><circle cx="52" cy="12" r="9"/>
     <circle cx="12" cy="52" r="9"/><circle cx="52" cy="52" r="9"/>
    </g>
    <g class="blades" stroke="#e9f3fa" stroke-width="1.6" stroke-linecap="round">
     <g class="spin" style="transform-origin:12px 12px"><line x1="4" y1="12" x2="20" y2="12"/></g>
     <g class="spin rev" style="transform-origin:52px 12px"><line x1="44" y1="12" x2="60" y2="12"/></g>
     <g class="spin rev" style="transform-origin:12px 52px"><line x1="4" y1="52" x2="20" y2="52"/></g>
     <g class="spin" style="transform-origin:52px 52px"><line x1="44" y1="52" x2="60" y2="52"/></g>
    </g>
    <rect x="24" y="22" width="16" height="22" rx="5" fill="#16293b" stroke="${color}" stroke-width="1.6"/>
    <circle cx="32" cy="25" r="3" fill="#7fe3ff"/>
    <circle cx="14" cy="14" r="2" fill="#ff3b3b" class="nav-light"/><circle cx="50" cy="14" r="2" fill="#31ff7a" class="nav-light"/>
   </svg></div></div>`;

 // ---------- map helpers ----------
 function clearMissionMarkers() {
  runId++;
  auto = false;
  Object.values(flights).forEach(f => {
   [f.marker, f.trailLine, f.sensor].forEach(l => { if (l && map.hasLayer(l)) map.removeLayer(l); });
  });
  flights = {};
  coverageLayer.clearLayers();
  audio.rotorStop();
  audio.stop('drone');
  Object.values(victimMarkers).forEach(marker => {
   if (map.hasLayer(marker)) map.removeLayer(marker);
  });
  victimMarkers = {};
  if (centerMarker) { map.removeLayer(centerMarker); centerMarker = null; }
  if (radiusCircle) { map.removeLayer(radiusCircle); radiusCircle = null; }
  if (window.waypointMarker) { map.removeLayer(window.waypointMarker); window.waypointMarker = null; }
  waypoint = null;
  updateButtons();
 }

 $('radius').addEventListener('input', () => {
  $('radiusValue').textContent = $('radius').value + ' m';
 });

 map.on('click', e => {
  if (!mission || mission.status !== 'Active') return;
  waypoint = e.latlng;
  if (window.waypointMarker) map.removeLayer(window.waypointMarker);
  window.waypointMarker = L.marker(waypoint, { draggable: true })
   .addTo(map).bindPopup('Next scan waypoint').openPopup();
  $('message').textContent = 'Waypoint selected. Click Scan Next Waypoint.';
 });

 // ---------- flight records ----------
 function ensureFlight(d, index) {
  if (flights[d.id]) return flights[d.id];
  const color = COLORS[index % COLORS.length];
  const state = F.create(d.latitude, d.longitude, 0);
  const grounded = d.status === 'Landed' || d.battery <= 0;
  if (!grounded) { F.takeoff(state); }
  const marker = L.marker([d.latitude, d.longitude], {
   icon: L.divIcon({ className: 'drone-sim-icon', html: droneSvg(color), iconSize: [46, 46], iconAnchor: [23, 23] }),
   zIndexOffset: 1000
  }).addTo(map).bindPopup(d.name);
  const trailLine = L.polyline([], { color, weight: 2, opacity: .75, dashArray: '2 5' }).addTo(map);
  const sensor = L.circle([d.latitude, d.longitude], {
   radius: SENSOR_RANGE_M, color, weight: 1, fillOpacity: .06, opacity: 0
  }).addTo(map);
  const f = { id: d.id, name: d.name, index, color, state, home: { lat: d.latitude, lng: d.longitude },
   marker, trailLine, sensor, trail: [], lastTrail: null, waiters: [], busy: false, battery: d.battery };
  flights[d.id] = f;
  return f;
 }

 // Resolves true when the predicate becomes true, false if the mission was cancelled.
 function waitFor(f, predicate) {
  const myRun = runId;
  return new Promise(resolve => f.waiters.push({ predicate, resolve, myRun }));
 }
 const sleep = ms => new Promise(r => setTimeout(r, ms));
 const simSpeed = () => Number($('simSpeed')?.value || 4);

 async function flyTo(f, p) {
  if (f.state.mode === 'landed') F.takeoff(f.state);
  await waitFor(f, s => s.mode === 'hover' || s.mode === 'enroute');
  F.flyTo(f.state, p.lat, p.lng);
  return waitFor(f, s => s.arrived);
 }

 let last = performance.now();
 function frame(now) {
  const real = Math.min(0.1, (now - last) / 1000);
  last = now;
  const scaled = real * simSpeed();
  const steps = Math.max(1, Math.ceil(scaled / 0.05));
  let airborne = 0, speedSum = 0;
  Object.values(flights).forEach(f => {
   for (let i = 0; i < steps; i++) F.step(f.state, scaled / steps);
   const s = f.state;
   f.marker.setLatLng([s.lat, s.lng]);
   const body = f.marker.getElement()?.querySelector('.drone-body');
   if (body) {
    body.style.transform = `rotate(${s.heading}deg) skewX(${(s.roll * .4).toFixed(1)}deg)`;
    const lift = Math.min(14, s.alt / 4);
    body.style.filter =
     `drop-shadow(${lift * .5}px ${lift}px ${2 + lift / 3}px rgba(0,0,0,${s.alt > 1 ? .45 : .2}))`;
    f.marker.getElement().classList.toggle('flying', s.mode !== 'landed');
   }
   if (f.sensor.getLatLng) f.sensor.setLatLng([s.lat, s.lng]);
   if (!f.lastTrail || F.distance(f.lastTrail, s) > 4) {
    f.trail.push([s.lat, s.lng]);
    if (f.trail.length > 400) f.trail.shift();
    f.trailLine.setLatLngs(f.trail);
    f.lastTrail = { lat: s.lat, lng: s.lng };
   }
   const el = document.getElementById('tele-' + f.id);
   if (el) {
    el.textContent = `${s.speed.toFixed(1)} m/s · ALT ${Math.round(s.alt)} m · HDG ${String(Math.round(s.heading)).padStart(3, '0')}° · ${s.mode.toUpperCase()}`;
   }
   if (s.mode !== 'landed') { airborne++; speedSum += s.speed / F.DEFAULTS.maxSpeed; }
   f.waiters = f.waiters.filter(w => {
    if (w.myRun !== runId) { w.resolve(false); return false; }
    if (w.predicate(s)) { w.resolve(true); return false; }
    return true;
   });
  });
  if (airborne) { audio.rotorStart(); audio.rotorSet(speedSum / airborne, airborne); }
  else audio.rotorStop();
  requestAnimationFrame(frame);
 }
 requestAnimationFrame(frame);

 // ---------- mission actions ----------
 async function scanAt(f, p) {
  const myRun = runId;
  f.sensor.setStyle({ opacity: .8, fillOpacity: .16 });
  await sleep(1100 / simSpeed() + 250);                   // hover while the sensor sweeps
  if (myRun !== runId) return null;
  try {
   const d = await api('/api/drone/scan', {
    method: 'POST',
    body: JSON.stringify({ mission_id: mission.id, drone_id: f.id, lat: p.lat, lng: p.lng })
   });
   if (myRun !== runId) return null;
   L.circle([p.lat, p.lng], { radius: SENSOR_RANGE_M, color: f.color, weight: 0, fillColor: f.color, fillOpacity: .07 }).addTo(coverageLayer);
   f.battery = d.battery;
   scanStep++;
   $('message').textContent = `${f.name}: ${d.message} Battery ${d.battery}% (-${d.battery_cost}%).`;
   if (d.new_detections) audio.beep('detect');
   if (d.battery <= RESERVE_BATTERY && d.battery > 0) audio.beep('warning');
   const state = await api('/api/drone/mission');
   if (myRun === runId) render(state.mission);
   return d;
  } catch (e) {
   $('message').textContent = e.message;
   return null;
  } finally {
   f.sensor.setStyle({ opacity: 0, fillOpacity: .06 });
  }
 }

 async function returnHome(f) {
  const myRun = runId;
  $('message').textContent = `${f.name}: battery reserve reached, returning to base.`;
  if (!(await flyTo(f, f.home))) return;
  F.land(f.state);
  if (!(await waitFor(f, s => s.mode === 'landed'))) return;
  audio.beep('land');
  try {
   await api('/api/drone/land', { method: 'POST', body: JSON.stringify({ mission_id: mission.id, drone_id: f.id }) });
   if (myRun === runId) { const st = await api('/api/drone/mission'); render(st.mission); }
  } catch (e) { $('message').textContent = e.message; }
 }

 async function missionStep(f, p) {
  if (f.busy) return;
  f.busy = true; updateButtons();
  const myRun = runId;
  try {
   if (!(await flyTo(f, p))) return;
   const r = await scanAt(f, p);
   if (r && r.battery <= RESERVE_BATTERY && myRun === runId) await returnHome(f);
  } finally {
   f.busy = false; updateButtons();
  }
 }

 async function autoSearch() {
  if (!mission || mission.status !== 'Active') return;
  auto = true; updateButtons();
  const myRun = runId;
  const drones = mission.drones.filter(d => d.battery > RESERVE_BATTERY && d.status !== 'Landed');
  const plans = drones.map((d, i) => ({
   f: flights[d.id] || ensureFlight(d, mission.drones.indexOf(d)),
   points: F.lawnmower(mission.center, mission.radius_m, SENSOR_RANGE_M * 1.65, i, drones.length)
  }));
  $('message').textContent = `Auto search: ${plans.reduce((n, p) => n + p.points.length, 0)} lawn-mower waypoints split across ${plans.length} drone(s).`;
  await Promise.all(plans.map(async ({ f, points }) => {
   for (const p of points) {
    if (!auto || myRun !== runId) return;
    if (f.battery <= RESERVE_BATTERY) break;
    await missionStep(f, p);
    if (f.state.mode === 'landed') return;
   }
   if (auto && myRun === runId && f.state.mode !== 'landed') await returnHome(f);
  }));
  if (myRun === runId && auto) {
   auto = false;
   updateButtons();
   try {
    const completed = await api('/api/drone/complete', {
     method: 'POST',
     body: JSON.stringify({ mission_id: mission.id })
    });
    render(completed.mission);
    $('message').textContent =
     `Auto search complete. Mission automatically closed: ${completed.mission.found} of ${completed.mission.total_victims} simulated victims located.`;
    loadHistory();
   } catch (e) {
    $('message').textContent = `Search finished, but mission could not be closed automatically: ${e.message}`;
    updateButtons();
   }
  }
 }

 function updateButtons() {
  const active = mission && mission.status === 'Active';
  const flyable = active && mission.drones.some(d => d.battery > RESERVE_BATTERY && d.status !== 'Landed');
  const idle = !Object.values(flights).some(f => f.busy);
  $('scanBtn').disabled = !flyable || auto || !idle;
  $('autoBtn').disabled = !flyable || auto;
  $('autoBtn').textContent = auto ? '⏵ Auto search running…' : '▶ Auto search (lawn-mower)';
  $('stopAutoBtn').disabled = !auto;
  $('finishBtn').disabled = !active;
  $('deployBtn').disabled = !!active;
 }

 function render(m) {
  mission = m;
  $('missionStatus').textContent = m.status.toUpperCase();
  $('activeDrones').textContent =
   m.status === 'Active' ? m.drones.filter(d => d.status !== 'Landed').length : 0;
  $('victimsFound').textContent = `${m.found} / ${m.total_victims}`;
  const batteries = m.drones.map(d => d.battery);
  $('avgBattery').textContent = batteries.length
   ? Math.round(batteries.reduce((a, b) => a + b, 0) / batteries.length) + '%' : '—';
  $('coverage').textContent =
   Math.min(100, Math.round(m.drones.reduce((a, b) => a + b.coverage, 0))) + '%';

  $('fleet').innerHTML = m.drones.map(d => {
   const battery = Math.max(0, Math.min(100, Number(d.battery) || 0));
   const cov = Math.max(0, Math.min(100, Number(d.coverage) || 0));
   return `
   <article class="fleet-card">
    <header><span>🛸 ${escapeHTML(d.name)}</span><span>${escapeHTML(d.status)}</span></header>
    <div class="fleet-meta"><span>Battery</span><b>${battery}%</b></div>
    <div class="battery-track"><div class="battery-fill ${battery <= RESERVE_BATTERY ? 'low' : ''}" style="width:${battery}%"></div></div>
    <div class="fleet-meta"><span>Area covered by this drone</span><b>${cov.toFixed(1)}%</b></div>
    <div class="battery-track"><div class="battery-fill" style="width:${cov}%;background:#64b9ed"></div></div>
    <div class="fleet-meta"><span>Telemetry</span><span class="tele" id="tele-${Number(d.id)}">—</span></div>
   </article>`;
  }).join('') || '<div class="fleet-empty">No drones available.</div>';

  $('victimRows').innerHTML = m.victims.map(v => `
   <tr>
    <td>V-${escapeHTML(String(v.id ?? '').padStart(3, '0'))}</td>
    <td>${escapeHTML(v.condition)}</td>
    <td>${escapeHTML(v.confidence)}%</td>
    <td class="${v.status === 'Located' ? 'state-found' : 'state-pending'}">${escapeHTML(v.status)}</td>
    <td>${v.detected_by ? 'DRONE-' + escapeHTML(String(v.detected_by).padStart(2, '0')) : '—'}</td>
   </tr>`).join('') || '<tr><td colspan="5">No test points.</td></tr>';

  if (m.status === 'Active') {
   m.drones.forEach((d, i) => {
    const f = ensureFlight(d, i);
    f.battery = d.battery;
   });
   m.victims.forEach(v => {
    const p = [v.latitude, v.longitude];
    const found = v.status === 'Located';
    const ic = icon('leaflet-div-icon victim-icon ' + (found ? 'found' : ''), found ? '✓' : '!');
    if (victimMarkers[v.id]) {
     const was = victimMarkers[v.id]._found;
     victimMarkers[v.id].setIcon(ic);
     if (found && !was) pulse(p);
    } else {
     victimMarkers[v.id] = L.marker(p, { icon: ic }).addTo(map).bindPopup(
      `Simulated point V-${escapeHTML(v.id)}<br>${escapeHTML(v.condition)}<br>${escapeHTML(v.confidence)}% confidence`);
    }
    victimMarkers[v.id]._found = found;
   });
  } else {
   clearMissionMarkers();
  }
  updateButtons();
 }

 function pulse(p) {
  const ring = L.circle(p, { radius: 5, color: '#65e2b7', weight: 2, fillOpacity: 0 }).addTo(map);
  let r = 5;
  const id = setInterval(() => {
   r += 6; ring.setRadius(r); ring.setStyle({ opacity: Math.max(0, 1 - r / 90) });
   if (r > 90) { clearInterval(id); map.removeLayer(ring); }
  }, 40);
 }

 async function refresh() {
  try {
   const d = await api('/api/drone/mission');
   if (d.mission) {
    render(d.mission);
    if (d.mission.status === 'Active' && !centerMarker) {
     const c = d.mission.center;
     centerMarker = L.marker([c.lat, c.lng], { icon: icon('leaflet-div-icon center-icon', '⌖') })
      .addTo(map).bindPopup('Mission center');
     radiusCircle = L.circle([c.lat, c.lng], { radius: d.mission.radius_m, color: '#4dbed0', fillOpacity: .05 }).addTo(map);
     map.setView([c.lat, c.lng], 14);
    }
   }
  } catch (e) {
   $('message').textContent = e.message;
  }
 }

 // Deploy new mission
 $('deployBtn').addEventListener('click', async () => {
  try {
   const d = await api('/api/drone/mission', {
    method: 'POST',
    body: JSON.stringify({
     title: $('missionTitle').value, disaster: $('disaster').value,
     lat: $('lat').value, lng: $('lng').value, radius_m: $('radius').value
    })
   });
   clearMissionMarkers();
   scanStep = 0; selectedDrone = 0; waypoint = null;
   audio.beep('deploy');
   render(d.mission);
   const c = d.mission.center;
   centerMarker = L.marker([c.lat, c.lng], { icon: icon('leaflet-div-icon center-icon', '⌖') })
    .addTo(map).bindPopup('Mission center');
   radiusCircle = L.circle([c.lat, c.lng], { radius: d.mission.radius_m, color: '#4dbed0', fillOpacity: .05 }).addTo(map);
   map.fitBounds(radiusCircle.getBounds());
   $('message').textContent = d.message + ' Drones are taking off.';
   loadHistory();
  } catch (e) {
   $('message').textContent = e.message;
  }
 });

 // Manual: fly the next drone to a waypoint, then scan it
 $('scanBtn').addEventListener('click', () => {
  if (!mission) return;
  const available = mission.drones.filter(d => d.battery > RESERVE_BATTERY && d.status !== 'Landed');
  const drone = available[selectedDrone % (available.length || 1)];
  if (!drone) return;
  const c = mission.center;
  const p = waypoint || (() => {
   const a = (scanStep % 4) * Math.PI / 2;
   return F.offset(c.lat, c.lng, mission.radius_m * .45 * Math.sin(a), mission.radius_m * .45 * Math.cos(a));
  })();
  selectedDrone++;
  waypoint = null;
  if (window.waypointMarker) { map.removeLayer(window.waypointMarker); window.waypointMarker = null; }
  missionStep(ensureFlight(drone, mission.drones.indexOf(drone)), { lat: p.lat, lng: p.lng });
 });

 $('autoBtn').addEventListener('click', autoSearch);
 $('stopAutoBtn').addEventListener('click', () => {
  auto = false; updateButtons();
  $('message').textContent = 'Auto search stopped. Drones finish their current leg and hold position.';
 });

 // Finish mission and remove ALL map markers
 $('finishBtn').addEventListener('click', async () => {
  try {
   auto = false;
   const d = await api('/api/drone/complete', { method: 'POST', body: JSON.stringify({ mission_id: mission.id }) });
   render(d.mission);
   clearMissionMarkers();
   $('message').textContent = d.message;
   loadHistory();
  } catch (e) {
   $('message').textContent = e.message;
  }
 });

 async function loadHistory() {
  try {
   const d = await api('/api/drone/history');
   $('historyRows').innerHTML = d.missions.map(m => `
    <tr>
     <td>#${escapeHTML(m.id)} · ${escapeHTML(m.title)}</td>
     <td>${escapeHTML(m.disaster)}</td>
     <td>${escapeHTML(m.found)} / ${escapeHTML(m.total)}</td>
     <td>${escapeHTML(m.status)}</td>
     <td>${escapeHTML(m.created_at)}</td>
    </tr>`).join('') || '<tr><td colspan="5">No missions saved yet.</td></tr>';
  } catch (e) {
   $('historyRows').innerHTML = `<tr><td colspan="5">${escapeHTML(e.message)}</td></tr>`;
  }
 }

 $('refreshHistory').addEventListener('click', loadHistory);
 refresh();
 loadHistory();
})();
