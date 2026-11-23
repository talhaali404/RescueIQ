function getLocation(){
  if(!navigator.geolocation){alert("Geolocation is not supported by this browser.");return;}
  navigator.geolocation.getCurrentPosition(pos=>{
    document.getElementById("latitude").value=pos.coords.latitude.toFixed(6);
    document.getElementById("longitude").value=pos.coords.longitude.toFixed(6);
  },()=>alert("Could not get location. Enter coordinates manually."));
}
