/* Refresh only the citizen's own incident tracking data; never reload the page. */
(() => {
  const endpoint = '/api/my-reports';
  const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const stages = ['Pending', 'Assigned', 'In Progress', 'Resolved'];
  function render(data) {
    const counts = data.counts || {};
    const total = document.getElementById('myReportsTotal');
    const active = document.getElementById('myReportsActive');
    const resolved = document.getElementById('myReportsResolved');
    if (total) total.textContent = counts.total ?? 0;
    if (active) active.textContent = counts.active ?? 0;
    if (resolved) resolved.textContent = counts.resolved ?? 0;
    const list = document.getElementById('myReportsLiveList');
    if (!list) return;
    if (!data.reports || !data.reports.length) {
      list.innerHTML = '<div class="empty-reports"><h2>No reports yet</h2><p>When you submit an incident, it will appear here so you can track its progress.</p><a class="btn primary" href="/report">Report your first incident</a></div>';
      return;
    }
    list.innerHTML = '<div class="report-list">' + data.reports.map(r => {
      const status = stages.includes(r.status) ? r.status : 'Pending';
      const current = stages.indexOf(status);
      const badges = `<div class="report-badges"><span class="report-badge status-${status.toLowerCase().replaceAll(' ','-')}">${escapeHTML(status)}</span><span class="report-badge">${escapeHTML(r.severity)} priority</span></div>`;
      const track = `<div class="tracking" aria-label="Incident progress">${stages.map((s,i)=>`<div class="track-step ${i<=current?'done':''}">${s}</div>`).join('')}</div>`;
      const eta = r.status === 'Resolved' ? 'Incident marked resolved' : (r.estimated_time ? `Estimated response: <strong>${escapeHTML(r.estimated_time)} min</strong>` : 'Response estimate not available');
      return `<article class="report-card"><div class="report-card-top"><div><h2>${escapeHTML(r.title)}</h2><div class="report-meta">Incident #RQ-${String(r.id).padStart(4,'0')} · ${escapeHTML(r.category)} · ${escapeHTML(r.location)}</div>${badges}</div><div class="report-meta">Submitted: ${escapeHTML(r.created_at)}</div></div>${track}<div class="report-card-bottom"><span>Assigned team: <strong>${escapeHTML(r.assigned_to || 'Awaiting assignment')}</strong></span><span>${eta}</span></div></article>`;
    }).join('') + '</div>';
  }
  async function refresh() {
    try {
      const response = await fetch(endpoint, {headers:{'Accept':'application/json'}, cache:'no-store'});
      if (response.ok) render(await response.json());
    } catch (error) { console.warn('My Reports refresh failed:', error); }
  }
  refresh();
  window.setInterval(refresh, 5000);
})();
