(()=> {
  const mapEl=document.getElementById('rescueiq-terrain-map');
  if(!mapEl||!window.maplibregl)return;
  const locations={
    swat:{center:[72.36265,34.7795],zoom:12.5,title:'Swat Valley · Mingora'},
    kalam:{center:[72.5771,35.4908],zoom:10,title:'Kalam · Swat'},
    bahrain:{center:[72.5365,35.2072],zoom:11,title:'Bahrain · Swat'},
    chitral:{center:[71.7864,35.8518],zoom:10,title:'Chitral'},
    gilgit:{center:[74.3142,35.9208],zoom:10,title:'Gilgit'}
  };
  const $=id=>document.getElementById(id);
  let terrainReady=false;
  let floodAnimation=null;
  let floodVisible=false;
  const setLocalAssetVisibility=(layerIds,visible)=>layerIds.forEach(id=>{
    if(map.getLayer(id))map.setLayoutProperty(id,'visibility',visible?'visible':'none');
  });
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
      const makeCorridor=width=>{
        const left=[],right=[];
        trainingRiverLine.forEach((point,index)=>{
          const prev=trainingRiverLine[Math.max(0,index-1)];
          const next=trainingRiverLine[Math.min(trainingRiverLine.length-1,index+1)];
          const dx=(next[0]-prev[0])*cosLat;
          const dy=next[1]-prev[1];
          const length=Math.hypot(dx,dy)||1;
          const nx=-dy/length, ny=dx/length;
          left.push([point[0]+(nx*width)/cosLat,point[1]+ny*width]);
          right.push([point[0]-(nx*width)/cosLat,point[1]-ny*width]);
        });
        return [...left,...right.reverse(),left[0]];
      };
      return {type:'FeatureCollection',features:[
        {type:'Feature',properties:{kind:'illustrative-extent'},geometry:{type:'Polygon',coordinates:[makeCorridor(halfWidth)]}},
        {type:'Feature',properties:{kind:'water-core'},geometry:{type:'Polygon',coordinates:[makeCorridor(halfWidth*0.42)]}},
        {type:'Feature',properties:{kind:'river-channel-demo'},geometry:{type:'LineString',coordinates:trainingRiverLine}},
        {type:'Feature',properties:{kind:'flow-ripples'},geometry:{type:'LineString',coordinates:trainingRiverLine}}
      ]};
    };
    map.addSource('swat-training-flood',{type:'geojson',data:buildTrainingFloodData(0.0025)});
    map.addLayer({id:'training-flood-extent',type:'fill',source:'swat-training-flood',filter:['==',['get','kind'],'illustrative-extent'],layout:{visibility:'none'},paint:{'fill-color':'#087fc2','fill-opacity':0.34}});
    map.addLayer({id:'training-flood-core',type:'fill',source:'swat-training-flood',filter:['==',['get','kind'],'water-core'],layout:{visibility:'none'},paint:{'fill-color':'#27baff','fill-opacity':0.42}});
    map.addLayer({id:'training-flood-edge',type:'line',source:'swat-training-flood',filter:['==',['get','kind'],'illustrative-extent'],layout:{visibility:'none','line-join':'round'},paint:{'line-color':'#8ce4ff','line-width':2.5,'line-opacity':0.95,'line-blur':0.3}});
    map.addLayer({id:'training-flood-flow',type:'line',source:'swat-training-flood',filter:['==',['get','kind'],'river-channel-demo'],layout:{visibility:'none','line-cap':'round','line-join':'round'},paint:{'line-color':'#38c5ff','line-width':8,'line-opacity':0.78,'line-blur':1.8}});
    map.addLayer({id:'training-flood-ripples',type:'line',source:'swat-training-flood',filter:['==',['get','kind'],'flow-ripples'],layout:{visibility:'none','line-cap':'round','line-join':'round'},paint:{'line-color':'#d7f7ff','line-width':2,'line-opacity':0.8,'line-dasharray':[1,2]}});
    const trainingAssets={
      type:'FeatureCollection',
      features:[
        {type:'Feature',properties:{kind:'impact-zone',label:'SIM ZONE A'},geometry:{type:'Polygon',coordinates:[[[72.342,34.7972],[72.350,34.7970],[72.351,34.7990],[72.343,34.7992],[72.342,34.7972]]]}},
        {type:'Feature',properties:{kind:'impact-zone',label:'SIM ZONE B'},geometry:{type:'Polygon',coordinates:[[[72.365,34.7955],[72.374,34.7950],[72.375,34.7970],[72.366,34.7975],[72.365,34.7955]]]}},
        {type:'Feature',properties:{kind:'impact-zone',label:'SIM ZONE C'},geometry:{type:'Polygon',coordinates:[[[72.388,34.7948],[72.397,34.7950],[72.398,34.7970],[72.389,34.7968],[72.388,34.7948]]]}},
        {type:'Feature',properties:{kind:'building',label:'SIM BUILDING'},geometry:{type:'Point',coordinates:[72.347,34.8000]}},
        {type:'Feature',properties:{kind:'building',label:'SIM BUILDING'},geometry:{type:'Point',coordinates:[72.371,34.7982]}},
        {type:'Feature',properties:{kind:'building',label:'SIM BUILDING'},geometry:{type:'Point',coordinates:[72.393,34.7980]}},
        {type:'Feature',properties:{kind:'rescue',label:'SIM RESCUE UNIT 01'},geometry:{type:'Point',coordinates:[72.354,34.8020]}},
        {type:'Feature',properties:{kind:'rescue',label:'SIM RESCUE UNIT 02'},geometry:{type:'Point',coordinates:[72.382,34.8000]}}
      ]
    };
    map.addSource('swat-training-assets',{type:'geojson',data:trainingAssets});
    map.addLayer({id:'training-impact-zones',type:'fill',source:'swat-training-assets',filter:['==',['get','kind'],'impact-zone'],paint:{'fill-color':'#f59e0b','fill-opacity':0.23}});
    map.addLayer({id:'training-impact-outline',type:'line',source:'swat-training-assets',filter:['==',['get','kind'],'impact-zone'],paint:{'line-color':'#fbbf24','line-width':2,'line-dasharray':[2,1]}});
    map.addLayer({id:'training-building-points',type:'circle',source:'swat-training-assets',filter:['==',['get','kind'],'building'],paint:{'circle-radius':6,'circle-color':'#fb923c','circle-stroke-color':'#fff7ed','circle-stroke-width':1.5}});
    map.addLayer({id:'training-building-labels',type:'symbol',source:'swat-training-assets',filter:['==',['get','kind'],'building'],layout:{'text-field':['get','label'],'text-size':10,'text-offset':[0,1.2],'text-anchor':'top'},paint:{'text-color':'#fff7ed','text-halo-color':'#17212b','text-halo-width':1.2}});
    map.addLayer({id:'training-rescue-points',type:'circle',source:'swat-training-assets',filter:['==',['get','kind'],'rescue'],paint:{'circle-radius':8,'circle-color':'#22c55e','circle-stroke-color':'#ecfdf5','circle-stroke-width':2}});
    map.addLayer({id:'training-rescue-labels',type:'symbol',source:'swat-training-assets',filter:['==',['get','kind'],'rescue'],layout:{'text-field':['get','label'],'text-size':10,'text-offset':[0,1.4],'text-anchor':'top'},paint:{'text-color':'#bbf7d0','text-halo-color':'#10231b','text-halo-width':1.3}});

    // Load mapped OpenStreetMap buildings, roads and bridges for Mingora.
    // These are geographic features, not verified damage or passability reports.
    const loadMingoraOSMAssets=async()=>{
      const bbox='34.765,72.335,34.795,72.390';
      const query='[out:json][timeout:25];(way["building"]('+bbox+');way["highway"]('+bbox+');way["bridge"]('+bbox+'););out body geom;';
      const endpoints=['https://overpass-api.de/api/interpreter','https://overpass.kumi.systems/api/interpreter'];
      let payload=null;
      for(const endpoint of endpoints){
        try{
          const response=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded;charset=UTF-8'},body:'data='+encodeURIComponent(query)});
          if(!response.ok)throw new Error('OSM service returned '+response.status);
          payload=await response.json();
          break;
        }catch(error){console.warn('OSM asset source unavailable:',error);}
      }
      if(!payload||!Array.isArray(payload.elements))throw new Error('No OpenStreetMap feature response');
      const features=[];
      payload.elements.forEach(element=>{
        if(element.type!=='way'||!Array.isArray(element.geometry)||element.geometry.length<2)return;
        const coordinates=element.geometry.map(point=>[point.lon,point.lat]);
        const tags=element.tags||{};
        if(tags.building&&coordinates.length>=4&&coordinates[0][0]===coordinates[coordinates.length-1][0]&&coordinates[0][1]===coordinates[coordinates.length-1][1]){
          features.push({type:'Feature',properties:{kind:'building',name:tags.name||'Mapped building',height:Number.parseFloat(tags.height)||0,minHeight:Number.parseFloat(tags.min_height)||0,levels:Number.parseFloat(tags['building:levels'])||0},geometry:{type:'Polygon',coordinates:[coordinates]}});
        }
        if(tags.highway){
          features.push({type:'Feature',properties:{kind:'road',class:tags.highway,name:tags.name||'',surface:tags.surface||''},geometry:{type:'LineString',coordinates}});
        }
        if(tags.bridge&&tags.bridge!=='no'){
          features.push({type:'Feature',properties:{kind:'bridge',name:tags.name||'Mapped bridge'},geometry:{type:'LineString',coordinates}});
        }
      });
      if(!features.length)throw new Error('No mapped local features found in this area');
      map.addSource('mingora-osm-assets',{type:'geojson',data:{type:'FeatureCollection',features}});
      map.addLayer({id:'osm-building-footprints',type:'fill',source:'mingora-osm-assets',filter:['==',['get','kind'],'building'],minzoom:13.5,paint:{'fill-color':'#d6b98c','fill-opacity':0.82,'fill-outline-color':'#fff0d2'}});
      map.addLayer({id:'osm-building-extrusions',type:'fill-extrusion',source:'mingora-osm-assets',filter:['==',['get','kind'],'building'],minzoom:13.5,paint:{'fill-extrusion-color':['case',['>', ['get','levels'],4],'#a87950','#d2ad7d'],'fill-extrusion-height':['case',['>', ['get','height'],0],['get','height'],['*',['max',['coalesce',['get','levels'],2],2],3.2]],'fill-extrusion-base':['coalesce',['get','minHeight'],0],'fill-extrusion-opacity':0.96,'fill-extrusion-vertical-gradient':true}});
      map.addLayer({id:'osm-road-lines',type:'line',source:'mingora-osm-assets',filter:['==',['get','kind'],'road'],paint:{'line-color':['match',['get','class'],'motorway','#f59e0b','trunk','#f59e0b','primary','#fbbf24','secondary','#fde68a','#e5e7eb'],'line-width':['interpolate',['linear'],['zoom'],10,0.7,14,2.2,17,4.5],'line-opacity':0.88}});
      map.addLayer({id:'osm-bridge-lines',type:'line',source:'mingora-osm-assets',filter:['==',['get','kind'],'bridge'],paint:{'line-color':'#f97316','line-width':['interpolate',['linear'],['zoom'],10,2,15,5,18,8],'line-opacity':1}});
      $('status-local-assets').textContent=features.length+' mapped features';
      $('status-local-assets').classList.remove('muted');
    };
    loadMingoraOSMAssets().catch(error=>{
      console.warn('Could not load Mingora OpenStreetMap assets:',error);
      $('status-local-assets').textContent='Unavailable · check internet';
    });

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
  const setLayerVisibility=(ids,visible)=>ids.forEach(id=>{if(map.getLayer(id))map.setLayoutProperty(id,'visibility',visible?'visible':'none');});
  $('layer-impact-zones').addEventListener('change',event=>setLayerVisibility(['training-impact-zones','training-impact-outline'],event.target.checked));
  $('layer-buildings').addEventListener('change',event=>setLayerVisibility(['training-building-points','training-building-labels'],event.target.checked));
  $('layer-rescue-units').addEventListener('change',event=>setLayerVisibility(['training-rescue-points','training-rescue-labels'],event.target.checked));
  $('layer-osm-buildings').addEventListener('change',event=>setLocalAssetVisibility(['osm-building-extrusions','osm-building-footprints'],event.target.checked));
  $('layer-osm-roads').addEventListener('change',event=>setLocalAssetVisibility(['osm-road-lines'],event.target.checked));
  $('layer-osm-bridges').addEventListener('change',event=>setLocalAssetVisibility(['osm-bridge-lines'],event.target.checked));

  const floodButton=$('sim-run-flood');
  const stopFlood=()=>{
    floodVisible=false;
    ['training-flood-extent','training-flood-core','training-flood-edge','training-flood-flow','training-flood-ripples'].forEach(id=>{if(map.getLayer(id))map.setLayoutProperty(id,'visibility','none');});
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
    const expansion=[0.0028,0.0038,0.0050,0.0062,0.0072,0.0062,0.0050,0.0038];
    floodAnimation=setInterval(()=>{
      const width=expansion[phase%expansion.length];
      map.getSource('swat-training-flood').setData(buildTrainingFloodData(width));
      map.setPaintProperty('training-flood-extent','fill-opacity',phase%2?0.39:0.30);
      map.setPaintProperty('training-flood-core','fill-opacity',phase%2?0.50:0.36);
      map.setPaintProperty('training-flood-flow','line-width',phase%2?11:8);
      map.setPaintProperty('training-flood-ripples','line-dasharray',phase%2?[1,2]:[2,2]);
      phase++;
    },900);
    $('sim-flood-note').textContent='Animated training scenario: water expands across a wider illustrative river corridor. This is a visual exercise, not measured or forecast.';
  });
  $('sim-location').addEventListener('change',()=>{
    if($('sim-location').value!=='swat'&&floodVisible)stopFlood();
  });
  $('sim-tilt').addEventListener('click',()=>map.easeTo({pitch:map.getPitch()>35?0:52,duration:900}));
  $('sim-focus-city').addEventListener('click',()=>{
    if($('sim-location').value!=='swat'){
      $('sim-flood-note').textContent='The detailed 3D building view is currently available for Mingora, Swat.';
      return;
    }
    map.flyTo({center:[72.36265,34.7795],zoom:15.4,pitch:62,bearing:-12,duration:1600});
  });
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