
(() => {
 const $ = id => document.getElementById(id);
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

 const map = L.map('droneMap').setView([25.3960, 68.3578], 14);

 L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19,
  attribution: '&copy; OpenStreetMap'
 }).addTo(map);

 let mission = null;
 let droneMarkers = {};
 let victimMarkers = {};
 let centerMarker = null;
 let radiusCircle = null;
 let selectedDrone = 0;
 let waypoint = null;
 let scanStep = 0;

 const icon = (cls, txt) => L.divIcon({
  className: cls,
  html: txt,
  iconSize: [28, 28],
  iconAnchor: [14, 14]
 });

 // Remove ALL mission markers and circle
 function clearMissionMarkers() {
  Object.values(droneMarkers).forEach(marker => {
   if (map.hasLayer(marker)) map.removeLayer(marker);
  });

  Object.values(victimMarkers).forEach(marker => {
   if (map.hasLayer(marker)) map.removeLayer(marker);
  });

  droneMarkers = {};
  victimMarkers = {};

  if (centerMarker) {
   map.removeLayer(centerMarker);
   centerMarker = null;
  }

  if (radiusCircle) {
   map.removeLayer(radiusCircle);
   radiusCircle = null;
  }

  if (window.waypointMarker) {
   map.removeLayer(window.waypointMarker);
   window.waypointMarker = null;
  }

  waypoint = null;
 }

 $('radius').addEventListener('input', () => {
  $('radiusValue').textContent = $('radius').value + ' m';
 });

 map.on('click', e => {
  if (!mission || mission.status !== 'Active') return;

  waypoint = e.latlng;

  if (window.waypointMarker) {
   map.removeLayer(window.waypointMarker);
  }

  window.waypointMarker = L.marker(waypoint, {
   draggable: true
  }).addTo(map).bindPopup('Next scan waypoint').openPopup();

  $('message').textContent =
   'Waypoint selected. Click Scan Next Waypoint.';
 });

 function render(m) {
  mission = m;

  $('missionStatus').textContent = m.status.toUpperCase();

  $('activeDrones').textContent =
   m.status === 'Active'
    ? m.drones.filter(d => d.status !== 'Landed').length
    : 0;

  $('victimsFound').textContent =
   `${m.found} / ${m.total_victims}`;

  const batteries = m.drones.map(d => d.battery);

  $('avgBattery').textContent = batteries.length
   ? Math.round(
      batteries.reduce((a, b) => a + b, 0) / batteries.length
     ) + '%'
   : '—';

  $('coverage').textContent =
   (m.drones.length
    ? Math.round(
       m.drones.reduce((a, b) => a + b.coverage, 0) /
       m.drones.length
      )
    : 0) + '%';

  $('fleet').innerHTML = m.drones.map(d => `
   <article class="fleet-card">
    <header>
     <span>🛸 ${escapeHTML(d.name)}</span>
     <span>${escapeHTML(d.status)}</span>
    </header>

    <div class="fleet-meta">
     <span>Battery</span>
     <b>${Math.max(0, Math.min(100, Number(d.battery) || 0))}%</b>
    </div>

    <div class="battery-track">
     <div class="battery-fill" style="width:${Math.max(0, Math.min(100, Number(d.battery) || 0))}%"></div>
    </div>

    <div class="fleet-meta">
     <span>Scan coverage</span>
     <b>${Math.round(d.coverage)}%</b>
    </div>

    <div class="battery-track">
     <div class="battery-fill"
      style="width:${d.coverage}%;background:#64b9ed">
     </div>
    </div>

    <div class="fleet-meta">
     <span>Position</span>
     <span>
      ${Number(d.latitude).toFixed(4)},
      ${Number(d.longitude).toFixed(4)}
     </span>
    </div>
   </article>
  `).join('') || '<div class="fleet-empty">No drones available.</div>';

  $('victimRows').innerHTML = m.victims.map(v => `
   <tr>
    <td>V-${escapeHTML(String(v.id ?? '').padStart(3, '0'))}</td>
    <td>${escapeHTML(v.condition)}</td>
    <td>${escapeHTML(v.confidence)}%</td>
    <td class="${v.status === 'Located' ? 'state-found' : 'state-pending'}">
     ${escapeHTML(v.status)}
    </td>
    <td>
     ${v.detected_by
      ? 'DRONE-' + escapeHTML(String(v.detected_by).padStart(2, '0'))
      : '—'}
    </td>
   </tr>
  `).join('') || '<tr><td colspan="5">No test points.</td></tr>';

  // Show markers ONLY while mission is active
  if (m.status === 'Active') {

   m.drones.forEach(d => {
    const p = [d.latitude, d.longitude];

    if (droneMarkers[d.id]) {
     droneMarkers[d.id].setLatLng(p);
    } else {
     droneMarkers[d.id] = L.marker(p, {
      icon: icon('leaflet-div-icon drone-icon', '✈')
     }).addTo(map).bindPopup(d.name);
    }
   });

   m.victims.forEach(v => {
    const p = [v.latitude, v.longitude];
    const found = v.status === 'Located';

    if (victimMarkers[v.id]) {
     victimMarkers[v.id].setLatLng(p);
     victimMarkers[v.id].setIcon(
      icon(
       'leaflet-div-icon victim-icon ' + (found ? 'found' : ''),
       found ? '✓' : '!'
      )
     );
    } else {
     victimMarkers[v.id] = L.marker(p, {
      icon: icon(
       'leaflet-div-icon victim-icon ' + (found ? 'found' : ''),
       found ? '✓' : '!'
      )
     }).addTo(map).bindPopup(
      `Simulated point V-${v.id}<br>${v.condition}<br>${v.confidence}% confidence`
     );
    }
   });

  } else {
   // Completed mission: remove every marker
   clearMissionMarkers();
  }

  $('scanBtn').disabled =
   m.status !== 'Active' || !m.drones.some(d => d.battery > 0);

  $('finishBtn').disabled = m.status !== 'Active';
  $('deployBtn').disabled = m.status === 'Active';
 }

 async function refresh() {
  try {
   const d = await api('/api/drone/mission');

   if (d.mission) {
    render(d.mission);

    if (d.mission.status === 'Active' && !centerMarker) {
     const c = d.mission.center;

     centerMarker = L.marker([c.lat, c.lng], {
      icon: icon('leaflet-div-icon center-icon', '⌖')
     }).addTo(map).bindPopup('Mission center');

     radiusCircle = L.circle([c.lat, c.lng], {
      radius: d.mission.radius_m,
      color: '#4dbed0',
      fillOpacity: .05
     }).addTo(map);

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
     title: $('missionTitle').value,
     disaster: $('disaster').value,
     lat: $('lat').value,
     lng: $('lng').value,
     radius_m: $('radius').value
    })
   });

   // Clear old mission markers
   clearMissionMarkers();

   scanStep = 0;
   selectedDrone = 0;
   waypoint = null;

   render(d.mission);

   const c = d.mission.center;

   centerMarker = L.marker([c.lat, c.lng], {
    icon: icon('leaflet-div-icon center-icon', '⌖')
   }).addTo(map).bindPopup('Mission center');

   radiusCircle = L.circle([c.lat, c.lng], {
    radius: d.mission.radius_m,
    color: '#4dbed0',
    fillOpacity: .05
   }).addTo(map);

   map.fitBounds(radiusCircle.getBounds());

   $('message').textContent = d.message;
   loadHistory();

  } catch (e) {
   $('message').textContent = e.message;
  }
 });

 // Scan next waypoint
 $('scanBtn').addEventListener('click', async () => {
  if (!mission) return;

  const availableDrones = mission.drones.filter(d => d.battery > 0);

  const drone = availableDrones.sort(
   (a, b) => a.battery - b.battery
  )[selectedDrone % availableDrones.length];

  if (!drone) return;

  const c = mission.center;

  let p = waypoint || (() => {
   const a = (scanStep % 4) * Math.PI / 2;
   const dist = mission.radius_m * .45;

   return L.latLng(
    c.lat + (dist * Math.cos(a)) / 111320,
    c.lng + (dist * Math.sin(a)) /
     (111320 * Math.cos(c.lat * Math.PI / 180))
   );
  })();

  try {
   const d = await api('/api/drone/scan', {
    method: 'POST',
    body: JSON.stringify({
     mission_id: mission.id,
     drone_id: drone.id,
     lat: p.lat,
     lng: p.lng
    })
   });

   scanStep++;
   selectedDrone++;
   waypoint = null;

   if (window.waypointMarker) {
    map.removeLayer(window.waypointMarker);
    window.waypointMarker = null;
   }

   $('message').textContent =
    d.message + ` Battery: ${d.battery}%.`;

   const state = await api('/api/drone/mission');

   render(state.mission);

   if (d.new_detections) {
    $('message').textContent += ' Detection saved to register.';
   }

  } catch (e) {
   $('message').textContent = e.message;
  }
 });

 // Finish mission and remove ALL map markers
 $('finishBtn').addEventListener('click', async () => {
  try {
   const d = await api('/api/drone/complete', {
    method: 'POST',
    body: JSON.stringify({
     mission_id: mission.id
    })
   });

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
    </tr>
   `).join('') ||
    '<tr><td colspan="5">No missions saved yet.</td></tr>';

  } catch (e) {
   $('historyRows').innerHTML =
    `<tr><td colspan="5">${escapeHTML(e.message)}</td></tr>`;
  }
 }

 $('refreshHistory').addEventListener('click', loadHistory);

 refresh();
 loadHistory();

})();
