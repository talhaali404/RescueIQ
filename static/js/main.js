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
