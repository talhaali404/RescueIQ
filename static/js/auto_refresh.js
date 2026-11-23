/* RescueIQ smart refresh: fetches fresh server data without reloading pages.
   Never refreshes forms, user input, Leaflet simulations, or the whole document. */
(function () {
  if (document.visibilityState === 'hidden') return;
  const isAdmin = document.body && document.body.dataset.role === 'admin';
  if (!isAdmin) return;
  let busy = false;
  async function poll() {
    if (busy || document.visibilityState === 'hidden') return;
    busy = true;
    try {
      const response = await fetch('/api/dashboard-data', {
        headers: { 'Accept': 'application/json' }, cache: 'no-store'
      });
      if (response.status === 401 || response.status === 403) return;
      if (!response.ok) throw new Error('Refresh request failed: ' + response.status);
      const data = await response.json();
      window.dispatchEvent(new CustomEvent('rescueiq:data-updated', { detail: data }));
    } catch (error) { console.debug('RescueIQ background refresh:', error.message); }
    finally { busy = false; }
  }
  window.setInterval(poll, 2000);
})();
