function getLocation(){
  if(!navigator.geolocation){alert("Geolocation is not supported by this browser.");return;}
  navigator.geolocation.getCurrentPosition(pos=>{
    document.getElementById("latitude").value=pos.coords.latitude.toFixed(6);
    document.getElementById("longitude").value=pos.coords.longitude.toFixed(6);
  },()=>alert("Could not get location. Enter coordinates manually."));
}


// Grouped navigation: keep only one menu open and dismiss on outside interaction.
(function initNavigationMenus() {
  const menus = Array.from(document.querySelectorAll(".main-nav .nav-menu"));
  if (!menus.length) return;

  menus.forEach((menu) => {
    const summary = menu.querySelector(":scope > summary");
    if (!summary) return;

    summary.addEventListener("click", (event) => {
      event.preventDefault();
      const shouldOpen = !menu.open;
      menus.forEach((other) => {
        other.open = false;
      });
      menu.open = shouldOpen;
    });

    menu.querySelectorAll(".nav-dropdown a").forEach((link) => {
      link.addEventListener("click", () => {
        menus.forEach((other) => {
          other.open = false;
        });
      });
    });
  });

  document.addEventListener("click", (event) => {
    if (event.target.closest(".main-nav .nav-menu")) return;
    menus.forEach((menu) => {
      menu.open = false;
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    menus.forEach((menu) => {
      menu.open = false;
    });
  });
})();

/* Keep the shared navigation unread badge current on every authenticated page. */
(function initUnreadNotificationBadge() {
  const badge = document.getElementById("navUnreadCount");
  if (!badge) return;
  async function refreshUnreadCount() {
    try {
      const response = await fetch("/api/notifications?after_id=0", {
        headers: {"Accept":"application/json"}, cache:"no-store"
      });
      if (!response.ok) return;
      const data = await response.json();
      const count = Math.max(0, Number(data.unread_count) || 0);
      badge.textContent = count > 99 ? "99+" : String(count);
      badge.hidden = count === 0;
      badge.setAttribute("aria-label", count + " unread notifications");
    } catch (error) {
      // Retain the server-rendered count when the network is temporarily unavailable.
    }
  }
  refreshUnreadCount();
  window.setInterval(refreshUnreadCount, 5000);
})();

document.addEventListener('DOMContentLoaded',()=>{
 const bar=document.getElementById('pageLoading');
 if(!bar)return;
 let clearTimer=null;
 const showLoading=()=>{
  bar.classList.add('active');
  window.clearTimeout(clearTimer);
  // Safety fallback for client-side tab changes, blocked navigation or failed requests.
  clearTimer=window.setTimeout(()=>bar.classList.remove('active'),8000);
 };
 const hideLoading=()=>{
  window.clearTimeout(clearTimer);
  bar.classList.remove('active');
 };
 document.querySelectorAll('a[href]').forEach(link=>{
  const href=link.getAttribute('href')||'';
  if(link.target==='_blank'||href.startsWith('#')||href.startsWith('javascript:')||link.hasAttribute('download'))return;
  link.addEventListener('click',event=>{
   if(event.defaultPrevented||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
   try{
    const target=new URL(link.href,window.location.href);
    if(target.origin!==window.location.origin)return;
    if(target.pathname===window.location.pathname&&target.search===window.location.search)return;
   }catch(_){return;}
   showLoading();
  });
 });
 document.querySelectorAll('form').forEach(form=>{
  form.addEventListener('submit',()=>{
   const submit=form.querySelector('button[type="submit"],button:not([type]),input[type="submit"]');
   if(submit&&!submit.disabled){submit.disabled=true;submit.setAttribute('aria-busy','true');}
   showLoading();
  });
 });
 // Clear progress as soon as the destination document finishes loading.
 window.addEventListener('load',hideLoading,{once:true});
 const restorePendingSubmitControls=()=>{
  document.querySelectorAll('button[aria-busy="true"]').forEach(button=>{
   button.disabled=false;
   button.removeAttribute('aria-busy');
  });
 };
 window.addEventListener('pageshow',()=>{
  hideLoading();
  // Safari and other browsers can restore a submitted page from the back-forward cache.
  // Clear the stale busy state so forms remain usable after returning to the page.
  if(window.matchMedia&&window.matchMedia('(min-width: 761px)').matches)restorePendingSubmitControls();
 });
 window.addEventListener('pagehide',()=>window.clearTimeout(clearTimer));
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)hideLoading();});
 window.addEventListener('popstate',hideLoading);
 // Mobile browsers can restore a page without a normal navigation lifecycle.
 window.setTimeout(hideLoading,1200);
});


/* Auto-dismiss server flash messages as floating toast notifications. */
(function initToastNotifications(){
  function dismissToast(toast){
    if(!toast||toast.classList.contains("is-leaving"))return;
    toast.classList.add("is-leaving");
    window.setTimeout(()=>toast.remove(),300);
  }
  document.querySelectorAll(".toast-notification").forEach(toast=>{
    const timer=window.setTimeout(()=>dismissToast(toast),5000);
    const close=toast.querySelector(".toast-close");
    close?.addEventListener("click",()=>{
      window.clearTimeout(timer);
      dismissToast(toast);
    });
  });
})();
