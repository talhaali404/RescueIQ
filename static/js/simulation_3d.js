(()=> {
  const mapEl=document.getElementById('rescueiq-terrain-map');
  if(!mapEl||!window.maplibregl)return;
  const locations={
    swat:{center:[72.36265,34.7795],zoom:12,title:'Swat Valley · Mingora'},
    kalam:{center:[72.5771,35.4908],zoom:10,title:'Kalam · Swat'},
    bahrain:{center:[72.5365,35.2072],zoom:11,title:'Bahrain · Swat'},
    chitral:{center:[71.7864,35.8518],zoom:10,title:'Chitral'},
    gilgit:{center:[74.3142,35.9208],zoom:10,title:'Gilgit'}
  };
  const $=id=>document.getElementById(id);
  let terrainReady=false;
  let floodAnimation=null;
  let floodVisible=false;
  const map=new maplibregl.Map({
    container:mapEl,
    center:locations.swat.center,
    zoom:locations.swat.zoom,
    pitch:52,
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
        {id:'satellite-raster',type:'raster',source:'satellite',layout:{visibility:'visible'}},
        {id:'terrain-hillshade',type:'hillshade',source:'terrainDem',layout:{visibility:'none'},paint:{'hillshade-shadow-color':'#182b35','hillshade-highlight-color':'#d7dfd0','hillshade-exaggeration':0.2}}
      ],
      terrain:{source:'terrainDem',exaggeration:0.8}
    }
  });
  map.addControl(new maplibregl.NavigationControl({visualizePitch:true}),'bottom-right');
  map.addControl(new maplibregl.ScaleControl({maxWidth:100,unit:'metric'}),'bottom-left');
  map.on('load',()=>{
    const trainingRiverLine=[
      [72.3260,34.7957],[72.3370,34.7960],[72.3480,34.7951],[72.3590,34.7940],
      [72.3700,34.7932],[72.3810,34.7929],[72.3920,34.7934],[72.4020,34.7942]
    ];
    const buildTrainingFloodData=(halfWidth)=>{
      const cosLat=Math.cos(34.795*Math.PI/180);
      const left=[],right=[];
      trainingRiverLine.forEach((point,index)=>{
        const prev=trainingRiverLine[Math.max(0,index-1)];
        const next=trainingRiverLine[Math.min(trainingRiverLine.length-1,index+1)];
        const dx=(next[0]-prev[0])*cosLat;
        const dy=next[1]-prev[1];
        const length=Math.hypot(dx,dy)||1;
        const nx=-dy/length, ny=dx/length;
        left.push([point[0]+(nx*halfWidth)/cosLat,point[1]+ny*halfWidth]);
        right.push([point[0]-(nx*halfWidth)/cosLat,point[1]-ny*halfWidth]);
      });
      return {type:'FeatureCollection',features:[
        {type:'Feature',properties:{kind:'illustrative-extent'},geometry:{type:'Polygon',coordinates:[[...left,...right.reverse(),left[0]]]}},
        {type:'Feature',properties:{kind:'river-channel-demo'},geometry:{type:'LineString',coordinates:trainingRiverLine}}
      ]};
    };
    map.addSource('swat-training-flood',{type:'geojson',data:buildTrainingFloodData(0.0025)});
    map.addLayer({id:'training-flood-extent',type:'fill',source:'swat-training-flood',filter:['==',['get','kind'],'illustrative-extent'],layout:{visibility:'none'},paint:{'fill-color':'#168eea','fill-opacity':0.28}});
    map.addLayer({id:'training-flood-edge',type:'line',source:'swat-training-flood',filter:['==',['get','kind'],'illustrative-extent'],layout:{visibility:'none'},paint:{'line-color':'#65c8ff','line-width':2,'line-opacity':0.9}});
    map.addLayer({id:'training-flood-flow',type:'line',source:'swat-training-flood',filter:['==',['get','kind'],'river-channel-demo'],layout:{visibility:'none','line-cap':'round','line-join':'round'},paint:{'line-color':'#32b8ff','line-width':9,'line-opacity':0.8,'line-blur':2}});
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
    map.flyTo({center:selected.center,zoom:selected.zoom,pitch:52,bearing:-18,duration:1800});
  });
  $('sim-location').addEventListener('change',()=>{
    const selected=locations[$('sim-location').value]||locations.swat;
    $('map-location-title').textContent=selected.title;
  });
  $('layer-terrain').addEventListener('change',event=>{
    map.setTerrain(event.target.checked?{source:'terrainDem',exaggeration:0.8}:null);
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
  const floodButton=$('sim-run-flood');
  const stopFlood=()=>{
    floodVisible=false;
    ['training-flood-extent','training-flood-edge','training-flood-flow'].forEach(id=>{if(map.getLayer(id))map.setLayoutProperty(id,'visibility','none');});
    if(floodAnimation){clearInterval(floodAnimation);floodAnimation=null;}
    if(floodButton)floodButton.textContent='Run training flood';
  };
  if(floodButton)floodButton.addEventListener('click',()=>{
    if(floodVisible){stopFlood();return;}
    if($('sim-location').value!=='swat'){
      $('sim-flood-note').textContent='This illustrative training overlay is currently configured for the Mingora area only.';
      return;
    }
    floodVisible=true;
    ['training-flood-extent','training-flood-edge','training-flood-flow'].forEach(id=>map.setLayoutProperty(id,'visibility','visible'));
    floodButton.textContent='Stop training flood';
    $('sim-flood-note').textContent='Illustrative training overlay only — not a measured or forecast flood boundary.';
    let phase=0;
    const expansion=[0.0025,0.0035,0.0048,0.0060,0.0070,0.0060,0.0048,0.0035];
    floodAnimation=setInterval(()=>{
      const width=expansion[phase%expansion.length];
      map.getSource('swat-training-flood').setData(buildTrainingFloodData(width));
      map.setPaintProperty('training-flood-extent','fill-opacity',phase%2?0.34:0.25);
      map.setPaintProperty('training-flood-flow','line-width',phase%2?12:9);
      phase++;
    },900);
    $('sim-flood-note').textContent='Animated training scenario: water expands across a wider illustrative river corridor. This is a visual exercise, not measured or forecast.';
  });
  $('sim-location').addEventListener('change',()=>{
    if($('sim-location').value!=='swat'&&floodVisible)stopFlood();
  });
  $('sim-tilt').addEventListener('click',()=>map.easeTo({pitch:map.getPitch()>35?0:52,duration:900}));
  $('sim-reset').addEventListener('click',()=>{
    const selected=locations[$('sim-location').value]||locations.swat;
    map.flyTo({center:selected.center,zoom:selected.zoom,pitch:52,bearing:-18,duration:1200});
  });
  $('sim-scenario').addEventListener('change',event=>{
    const names={flood:['Flash flood','Training-only flood overlay available for the Mingora area. It is illustrative and is not a live flood observation or forecast.'],landslide:['Landslide','Prepare a landslide-response scenario. No slope-failure prediction or debris simulation is active yet.'],earthquake:['Earthquake','Prepare an earthquake-response scenario. No structural damage or seismic prediction is active yet.'],fire:['Wildfire / fire','Prepare a fire-response scenario. No fire spread or smoke simulation is active yet.'],collapse:['Building collapse','Prepare a building-collapse response scenario. No structural damage simulation is active yet.'],accident:['Road accident','Prepare a road-accident response scenario. No collision animation is active yet.'],security:['Security emergency','Prepare a security-response scenario. No live security event data is connected.']};
    const item=names[event.target.value]||names.flood;
    $('brief-title').textContent=item[0];$('brief-description').textContent=item[1];
  });
  window.addEventListener('resize',()=>map.resize());
})();