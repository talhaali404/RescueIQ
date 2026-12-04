(()=> {
  const mapEl=document.getElementById('rescueiq-terrain-map');
  if(!mapEl||!window.maplibregl)return;
  const locations={
    swat:{center:[72.4258,35.2227],zoom:10.1,title:'Swat Valley · Mingora'},
    kalam:{center:[72.5771,35.4908],zoom:10,title:'Kalam · Swat'},
    bahrain:{center:[72.5365,35.2072],zoom:11,title:'Bahrain · Swat'},
    chitral:{center:[71.7864,35.8518],zoom:10,title:'Chitral'},
    gilgit:{center:[74.3142,35.9208],zoom:10,title:'Gilgit'}
  };
  const $=id=>document.getElementById(id);
  let terrainReady=false;
  const map=new maplibregl.Map({
    container:mapEl,
    center:locations.swat.center,
    zoom:locations.swat.zoom,
    pitch:62,
    bearing:-18,
    maxPitch:80,
    style:{
      version:8,
      sources:{
        osm:{type:'raster',tiles:['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],tileSize:256,attribution:'© OpenStreetMap contributors'},
        terrainDem:{type:'raster-dem',tiles:['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'],tileSize:256,encoding:'terrarium',maxzoom:15},
        satellite:{type:'raster',tiles:['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],tileSize:256,attribution:'Imagery © Esri, Maxar, Earthstar Geographics'}
      },
      layers:[
        {id:'osm-raster',type:'raster',source:'osm'},
        {id:'satellite-raster',type:'raster',source:'satellite',layout:{visibility:'none'}},
        {id:'terrain-hillshade',type:'hillshade',source:'terrainDem',paint:{'hillshade-shadow-color':'#182b35','hillshade-highlight-color':'#d7dfd0','hillshade-exaggeration':0.35}}
      ],
      terrain:{source:'terrainDem',exaggeration:1.25}
    }
  });
  map.addControl(new maplibregl.NavigationControl({visualizePitch:true}),'bottom-right');
  map.addControl(new maplibregl.ScaleControl({maxWidth:100,unit:'metric'}),'bottom-left');
  map.on('load',()=>{
    $('status-map').textContent='Connected';
    $('status-terrain').textContent='Terrain source ready';
    terrainReady=true;
    map.resize();
  });
  map.on('error',event=>{
    if(event&&event.sourceId==='terrainDem')$('status-terrain').textContent='Tile unavailable';
    if(event&&event.sourceId==='osm')$('status-map').textContent='Tile issue';
    if(event&&event.sourceId==='satellite')$('status-map').textContent='Imagery tile issue';
  });
  map.on('idle',()=>{if(!terrainReady)return;});
  $('sim-load-area').addEventListener('click',()=>{
    const selected=locations[$('sim-location').value]||locations.swat;
    $('map-location-title').textContent=selected.title;
    map.flyTo({center:selected.center,zoom:selected.zoom,pitch:62,bearing:-18,duration:1800});
  });
  $('sim-location').addEventListener('change',()=>{
    const selected=locations[$('sim-location').value]||locations.swat;
    $('map-location-title').textContent=selected.title;
  });
  $('layer-terrain').addEventListener('change',event=>{
    map.setTerrain(event.target.checked?{source:'terrainDem',exaggeration:1.25}:null);
  });
  $('layer-satellite').addEventListener('change',event=>{
    const satelliteOn=event.target.checked;
    map.setLayoutProperty('satellite-raster','visibility',satelliteOn?'visible':'none');
    map.setLayoutProperty('osm-raster','visibility',satelliteOn?'none':'visible');
    $('status-map').textContent=satelliteOn?'Satellite layer selected':'Street map selected';
  });
  $('layer-hillshade').addEventListener('change',event=>{
    if(map.getLayer('terrain-hillshade'))map.setLayoutProperty('terrain-hillshade','visibility',event.target.checked?'visible':'none');
  });
  $('sim-tilt').addEventListener('click',()=>map.easeTo({pitch:map.getPitch()>35?0:65,duration:900}));
  $('sim-reset').addEventListener('click',()=>{
    const selected=locations[$('sim-location').value]||locations.swat;
    map.flyTo({center:selected.center,zoom:selected.zoom,pitch:62,bearing:-18,duration:1200});
  });
  $('sim-scenario').addEventListener('change',event=>{
    const names={flood:['Flash flood','Prepare a flood-response scenario for the selected geographic area. No flood extent or water simulation is active yet.'],landslide:['Landslide','Prepare a landslide-response scenario. No slope-failure prediction or debris simulation is active yet.'],earthquake:['Earthquake','Prepare an earthquake-response scenario. No structural damage or seismic prediction is active yet.'],fire:['Wildfire / fire','Prepare a fire-response scenario. No fire spread or smoke simulation is active yet.'],collapse:['Building collapse','Prepare a building-collapse response scenario. No structural damage simulation is active yet.'],accident:['Road accident','Prepare a road-accident response scenario. No collision animation is active yet.'],security:['Security emergency','Prepare a security-response scenario. No live security event data is connected.']};
    const item=names[event.target.value]||names.flood;
    $('brief-title').textContent=item[0];$('brief-description').textContent=item[1];
  });
  window.addEventListener('resize',()=>map.resize());
})();