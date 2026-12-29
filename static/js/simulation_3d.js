(()=> {
  const mapEl=document.getElementById('rescueiq-terrain-map');
  if(!mapEl||!window.maplibregl)return;
  const locations={
    swat:{center:[72.36265,34.7795],zoom:12,title:'Swat Valley · Mingora',bbox:[34.74,72.30,34.83,72.43]},
    kalam:{center:[72.5771,35.4908],zoom:10,title:'Kalam · Swat',bbox:[35.45,72.53,35.53,72.63]},
    bahrain:{center:[72.5365,35.2072],zoom:11,title:'Bahrain · Swat',bbox:[35.17,72.49,35.25,72.59]},
    chitral:{center:[71.7864,35.8518],zoom:10,title:'Chitral',bbox:[35.80,71.73,35.91,71.85]},
    gilgit:{center:[74.3142,35.9208],zoom:10,title:'Gilgit',bbox:[35.87,74.25,35.98,74.39]}
  };
  const $=id=>document.getElementById(id);
  let terrainReady=false;
  let floodAnimation=null;
  let floodVisible=false;
  let osmBuildingsVisible=false;
  let osmBuildingsLoading=false;
  const osmBuildingCache={};
  let refreshLiveOperations=()=>{};
  let liveIncidents=[];
  let liveTeams=[];
  let selectedDispatchIncident=null;
  let earthquakeRunning=false,earthquakeStartAt=0;
  let startEarthquakeEffect=()=>{},stopEarthquakeEffect=()=>{};
  let earthquakeBaseBearing=null,earthquakeBasePitch=null;

  const map=new maplibregl.Map({
    container:mapEl,
    center:locations.swat.center,
    zoom:locations.swat.zoom,
    maxZoom:18.5,
    pitch:0,
    bearing:0,
    maxPitch:80,
    style:{
      version:8,
      glyphs:'https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf',
      sources:{
        osm:{type:'raster',tiles:['https://a.tile.openstreetmap.org/{z}/{x}/{y}.png','https://b.tile.openstreetmap.org/{z}/{x}/{y}.png','https://c.tile.openstreetmap.org/{z}/{x}/{y}.png'],tileSize:256,maxzoom:19,attribution:'© OpenStreetMap contributors'},
        
        terrainDem:{type:'raster-dem',tiles:['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'],tileSize:256,encoding:'terrarium',maxzoom:15},
        satellite:{type:'raster',tiles:['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],tileSize:256,maxzoom:19,attribution:'Imagery © Esri, Maxar, Earthstar Geographics'}
      },
      layers:[
        {id:'osm-raster',type:'raster',source:'osm'},
        {id:'satellite-raster',type:'raster',source:'satellite',layout:{visibility:'none'}},
        {id:'terrain-hillshade',type:'hillshade',source:'terrainDem',layout:{visibility:'none'},paint:{'hillshade-shadow-color':'#182b35','hillshade-highlight-color':'#d7dfd0','hillshade-exaggeration':0.2}}
      ],
    }
  });
  map.addControl(new maplibregl.NavigationControl({visualizePitch:true}),'bottom-right');
  map.addControl(new maplibregl.ScaleControl({maxWidth:100,unit:'metric'}),'bottom-left');
  const buildingsButton=$('sim-city-buildings');
  const buildingsStatus=$('status-buildings');
  const setBuildingsStatus=(message)=>{if(buildingsStatus)buildingsStatus.textContent=message;};
  let trainingImpactPolygons=[];
  const addBuildingLayers=()=>{
    if(!map.getLayer('osm-3d-buildings')){
      map.addLayer({id:'osm-3d-buildings',type:'fill-extrusion',source:'osm-building-footprints',minzoom:13,
        paint:{
          'fill-extrusion-color':['match',['get','building_type'],
            'industrial','#71879a','commercial','#8b9eae','retail','#9aabbb','warehouse','#71879a',
            'apartments','#8299aa','house','#a5b4c1','yes','#91a5b6','#91a5b6'],
          'fill-extrusion-height':['coalesce',['get','height'],['*',['coalesce',['get','levels'],2],3.2]],
          'fill-extrusion-base':0,'fill-extrusion-opacity':0.96,
          'fill-extrusion-vertical-gradient':true
        }});
    }
    if(!map.getLayer('osm-building-roof-caps')){
      map.addLayer({id:'osm-building-roof-caps',type:'fill-extrusion',source:'osm-building-footprints',minzoom:13,
        paint:{
          'fill-extrusion-color':'#526b7e',
          'fill-extrusion-base':['max',0,['-', ['coalesce',['get','height'],['*',['coalesce',['get','levels'],2],3.2]],0.55]],
          'fill-extrusion-height':['+', ['coalesce',['get','height'],['*',['coalesce',['get','levels'],2],3.2]],0.04],
          'fill-extrusion-opacity':0.98,'fill-extrusion-vertical-gradient':false
        }});
    }
    if(!map.getLayer('osm-outside-training-buildings-3d')){
      map.addLayer({id:'osm-outside-training-buildings-3d',type:'fill-extrusion',source:'osm-outside-training-buildings',minzoom:12.5,
        paint:{'fill-extrusion-color':'#3d9b7b','fill-extrusion-height':['coalesce',['get','height'],['*',['coalesce',['get','levels'],2],3.2]],'fill-extrusion-base':0,'fill-extrusion-opacity':0.94,'fill-extrusion-vertical-gradient':true}});
    }
    // Keep impact-highlight extrusions above the neutral mapped-building layer.
    if(map.getLayer('osm-impacted-buildings-3d'))map.moveLayer('osm-impacted-buildings-3d');
  };
  const setBuildingsVisibility=(visible)=>{
    osmBuildingsVisible=visible;
    ['osm-3d-buildings','osm-building-roof-caps','osm-outside-training-buildings-3d','osm-vector-buildings-3d'].forEach(id=>{
      if(map.getLayer(id))map.setLayoutProperty(id,'visibility',visible?'visible':'none');
    });
    if(buildingsButton)buildingsButton.textContent=visible?'Hide city buildings':'City buildings';
  };
  const addVectorBuildingFallback=()=>{
    // Do not render unverified vector-tile building geometry as scattered grey blocks.
    // Show buildings only when mapped footprint polygons are successfully retrieved.
    setBuildingsVisibility(false);
    setBuildingsStatus('Mapped building service unavailable · no placeholder blocks shown');
    if($('sim-flood-note'))$('sim-flood-note').textContent='Mapped building footprints are temporarily unavailable. The simulation hides incomplete placeholder geometry rather than displaying misleading blocks. Flood and rescue overlays remain training-only.';
  };
  const pointInRing=(point,ring)=>{
    let inside=false;
    for(let i=0,j=ring.length-1;i<ring.length;j=i++){
      const xi=ring[i][0],yi=ring[i][1],xj=ring[j][0],yj=ring[j][1];
      const crosses=((yi>point[1])!==(yj>point[1])) &&
        (point[0]<(xj-xi)*(point[1]-yi)/((yj-yi)||1e-12)+xi);
      if(crosses)inside=!inside;
    }
    return inside;
  };
  const syncImpactedBuildings=(data)=>{
    if(!map.getSource('osm-impacted-buildings'))return;
    const polygons=trainingImpactPolygons;
    const impacted=(data.features||[]).filter(feature=>{
      const ring=feature.geometry&&feature.geometry.coordinates&&feature.geometry.coordinates[0];
      if(!ring||!ring.length)return false;
      const center=ring.slice(0,-1).reduce((sum,p)=>[sum[0]+p[0],sum[1]+p[1]],[0,0]);
      center[0]/=(ring.length-1);center[1]/=(ring.length-1);
      return polygons.some(poly=>pointInRing(center,poly));
    });
    const impactedIds=new Set(impacted.map(feature=>feature.properties.osm_id));
    const outsideTrainingZones=(data.features||[]).filter(feature=>!impactedIds.has(feature.properties.osm_id));
    if(map.getSource('osm-outside-training-buildings'))map.getSource('osm-outside-training-buildings').setData({type:'FeatureCollection',features:outsideTrainingZones});
    map.getSource('osm-impacted-buildings').setData({type:'FeatureCollection',features:impacted});
    const status=buildingsStatus;
    if(status&&osmBuildingsVisible){
      status.textContent=(data.features||[]).length+' mapped · '+impacted.length+' inside illustrative zones';
    }
  };
  const loadOsmBuildings=async()=>{
    const key=$('sim-location').value;
    const area=locations[key]||locations.swat;
    if(osmBuildingsLoading)return;
    if(osmBuildingCache[key]){
      if(map.getSource('osm-building-footprints'))map.getSource('osm-building-footprints').setData(osmBuildingCache[key]);
      else map.addSource('osm-building-footprints',{type:'geojson',data:osmBuildingCache[key]});
      addBuildingLayers();
      syncImpactedBuildings(osmBuildingCache[key]);
      setBuildingsVisibility(true);
      setBuildingsStatus(osmBuildingCache[key].features.length+' mapped footprints · OpenStreetMap; heights may be estimated');return;
    }
    if(!area.bbox){setBuildingsStatus('Area boundary unavailable');return;}
    osmBuildingsLoading=true;setBuildingsStatus('Loading OpenStreetMap buildings…');
    if(buildingsButton)buildingsButton.disabled=true;
    try{
      const [south,west,north,east]=area.bbox;
      const query=`[out:json][timeout:18];way["building"](${south},${west},${north},${east});out tags geom;`;
      const mirrors=[
        'https://overpass-api.de/api/interpreter',
        'https://overpass.kumi.systems/api/interpreter',
        'https://overpass.private.coffee/api/interpreter'
      ];
      let payload=null,lastError=null;
      for(const endpoint of mirrors){
        const controller=new AbortController();
        const timeout=setTimeout(()=>controller.abort(),12000);
        try{
          const response=await fetch(endpoint+'?data='+encodeURIComponent(query),{
            headers:{'Accept':'application/json'},signal:controller.signal
          });
          if(!response.ok)throw new Error('Overpass server HTTP '+response.status);
          const contentType=(response.headers.get('content-type')||'').toLowerCase();
          if(!contentType.includes('json'))throw new Error('Overpass returned a non-JSON response');
          payload=await response.json();
          if(!Array.isArray(payload.elements))throw new Error('Unexpected OpenStreetMap response');
          break;
        }catch(error){lastError=error;console.warn('Building source unavailable:',endpoint,error);}
        finally{clearTimeout(timeout);}
      }
      if(!payload){
        console.warn('Overpass mirrors unavailable; switching to OpenFreeMap vector building tiles.',lastError);
        addVectorBuildingFallback();
        setBuildingsStatus('3D building tiles connected · OpenFreeMap / OpenStreetMap');
        if($('sim-flood-note'))$('sim-flood-note').textContent='Mapped 3D building tiles are displayed where available. Detailed impact-zone building highlights need the Overpass data service; flood and rescue overlays remain training-only.';
        if(map.getZoom()<15.2)map.easeTo({zoom:15.5,duration:900});
        return;
      }

      const features=(payload.elements||[]).filter(item=>item.type==='way'&&Array.isArray(item.geometry)&&item.geometry.length>=4)
        .slice(0,7000).map(item=>{
          const ring=item.geometry.map(point=>[point.lon,point.lat]);
          if(ring.length&& (ring[0][0]!==ring[ring.length-1][0]||ring[0][1]!==ring[ring.length-1][1]))ring.push(ring[0]);
          const tags=item.tags||{};
          const parsedHeight=parseFloat(String(tags.height||'').replace(/[^0-9.]/g,''));
          const parsedLevels=parseFloat(tags['building:levels']||'');
          const levels=Number.isFinite(parsedLevels)&&parsedLevels>0?Math.min(parsedLevels,60):2;
          const height=Number.isFinite(parsedHeight)&&parsedHeight>0?Math.min(parsedHeight,250):levels*3.2;
          return {type:'Feature',properties:{osm_id:item.id,height,levels,building_type:tags.building||'yes',height_source:Number.isFinite(parsedHeight)?'mapped':'estimated'},geometry:{type:'Polygon',coordinates:[ring]}};
        });
      if(!features.length)throw new Error('No mapped building footprints were returned for this area');
      const data={type:'FeatureCollection',features};
      osmBuildingCache[key]=data;
      if(map.getSource('osm-building-footprints'))map.getSource('osm-building-footprints').setData(data);
      else map.addSource('osm-building-footprints',{type:'geojson',data});
      addBuildingLayers();
      syncImpactedBuildings(data);
      setBuildingsVisibility(true);
      setBuildingsStatus(features.length+' mapped footprints · heights mapped or estimated');
      if(map.getZoom()<15.2)map.easeTo({zoom:15.5,duration:900});
    }catch(error){
      console.error('OSM building layer:',error);
      try{
        addVectorBuildingFallback();
        setBuildingsStatus('3D building tiles connected · OpenFreeMap / OpenStreetMap');
      }catch(fallbackError){
        console.error('Vector building fallback:',fallbackError);
        setBuildingsStatus('Building tiles unavailable · '+(fallbackError.message||'request failed'));
      }
      if($('sim-flood-note'))$('sim-flood-note').textContent='Using vector-tile building fallback where available. Detailed per-building training-zone highlights require the Overpass service; all disaster overlays remain illustrative.';
    }finally{
      osmBuildingsLoading=false;if(buildingsButton)buildingsButton.disabled=false;
    }
  };
  if(buildingsButton)buildingsButton.addEventListener('click',()=>{
    if(osmBuildingsVisible){setBuildingsVisibility(false);return;}
    loadOsmBuildings();
  });

  let threeDDisaster=null;
  const createThreeDisasterEngine=()=>{
    if(!window.THREE||threeDDisaster)return threeDDisaster;
    const THREE=window.THREE;
    const river=[[72.3260,34.7957],[72.3370,34.7960],[72.3480,34.7951],[72.3590,34.7940],[72.3700,34.7932],[72.3810,34.7929],[72.3920,34.7934],[72.4020,34.7942]];
    const scene=new THREE.Scene(),camera=new THREE.Camera();
    scene.add(new THREE.AmbientLight(0xffffff,0.9));
    const sunLight=new THREE.DirectionalLight(0xffffff,0.85);sunLight.position.set(-80,-120,180);scene.add(sunLight);
    const scale=maplibregl.MercatorCoordinate.fromLngLat({lng:72.36,lat:34.795},0).meterInMercatorCoordinateUnits();
    const toMercator=(lng,lat,alt)=>maplibregl.MercatorCoordinate.fromLngLat({lng,lat},alt);
    const terrainHeight=(lng,lat,offset=2)=>{const sampled=map.queryTerrainElevation?map.queryTerrainElevation([lng,lat]):null;return (Number.isFinite(sampled)?sampled:900)+offset;};
    const waterUniforms={uTime:{value:0},uRise:{value:0},uScale:{value:scale}};
    const vertices=[],uvs=[],indices=[],rows=90,cols=12,halfWidth=155,cosLat=Math.cos(34.795*Math.PI/180);
    for(let r=0;r<=rows;r++){
      const t=(r/rows)*(river.length-1),i=Math.min(Math.floor(t),river.length-2),f=t-i,a=river[i],b=river[i+1];
      const lng=a[0]+(b[0]-a[0])*f,lat=a[1]+(b[1]-a[1])*f,dx=(b[0]-a[0])*cosLat,dy=b[1]-a[1],len=Math.hypot(dx,dy)||1,nx=-dy/len,ny=dx/len;
      for(let c=0;c<=cols;c++){
        const side=(c/cols*2-1)*halfWidth;
        const p=toMercator(lng+(nx*side)/(111320*cosLat),lat+(ny*side)/111320,terrainHeight(lng+(nx*side)/(111320*cosLat),lat+(ny*side)/111320,1.5));
        vertices.push(p.x,p.y,p.z);
        uvs.push(r/rows,c/cols);
        if(r<rows&&c<cols){const k=r*(cols+1)+c;indices.push(k,k+cols+1,k+1,k+1,k+cols+1,k+cols+2);}
      }
    }
    const waterGeometry=new THREE.BufferGeometry();
    waterGeometry.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));waterGeometry.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));waterGeometry.setIndex(indices);
    let currentWaterWidth=55;
    const updateWaterWidth=width=>{
      currentWaterWidth=width;
      const attribute=waterGeometry.attributes.position;let offset=0;
      for(let r=0;r<=rows;r++){
        const t=(r/rows)*(river.length-1),i=Math.min(Math.floor(t),river.length-2),f=t-i,a=river[i],b=river[i+1];
        const lng=a[0]+(b[0]-a[0])*f,lat=a[1]+(b[1]-a[1])*f,dx=(b[0]-a[0])*cosLat,dy=b[1]-a[1],len=Math.hypot(dx,dy)||1,nx=-dy/len,ny=dx/len;
        for(let c=0;c<=cols;c++){
          const side=(c/cols*2-1)*width,vertexLng=lng+(nx*side)/(111320*cosLat),vertexLat=lat+(ny*side)/111320;
          const p=toMercator(vertexLng,vertexLat,terrainHeight(vertexLng,vertexLat,0.65));
          attribute.array[offset++]=p.x;attribute.array[offset++]=p.y;attribute.array[offset++]=p.z;
        }
      }
      attribute.needsUpdate=true;waterGeometry.computeVertexNormals();
    };
    updateWaterWidth(55);
    const waterMaterial=new THREE.ShaderMaterial({
      uniforms:waterUniforms,transparent:true,depthWrite:false,side:THREE.DoubleSide,
      vertexShader:'uniform float uTime; uniform float uRise; uniform float uScale; varying float vWave; varying vec2 vUv; void main(){vec3 p=position;vUv=uv;float flow=uv.x*118.0-uTime*2.15;float broad=sin(flow+sin(uv.y*8.0+uTime*0.22)*0.55);float crossWave=cos(uv.y*31.0-uTime*0.72+uv.x*13.0);float detail=sin(flow*1.9+uv.y*54.0)*0.18;float wave=broad*0.48+crossWave*0.34+detail;p.z+=uRise+wave*uScale*0.22;vWave=wave;gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.0);}',
      fragmentShader:'varying float vWave; varying vec2 vUv; void main(){float edge=min(vUv.y,1.0-vUv.y);float edgeFade=smoothstep(0.0,0.075,edge);float ripple=0.5+0.5*sin(vUv.x*165.0-vUv.y*24.0+vWave*2.4);float streak=smoothstep(0.72,0.96,0.5+0.5*sin(vUv.x*235.0-vUv.y*11.0+vWave));float foam=(1.0-smoothstep(0.0,0.055,edge))*0.22;float glint=smoothstep(0.78,0.98,ripple)*0.18+streak*0.055;vec3 deep=vec3(0.012,0.16,0.25);vec3 shallow=vec3(0.025,0.39,0.49);vec3 water=mix(deep,shallow,0.22+0.34*ripple);water+=vec3(0.38,0.72,0.76)*(glint+foam);float alpha=(0.48+0.20*ripple)*edgeFade+foam*0.28;gl_FragColor=vec4(water,alpha);}'
    });
    const water=new THREE.Mesh(waterGeometry,waterMaterial);water.frustumCulled=false;water.visible=false;scene.add(water);
    const makeCraft=color=>{
      const g=new THREE.Group();
      const hullMat=new THREE.MeshPhongMaterial({color,shininess:85,specular:0x8daab8});
      const deckMat=new THREE.MeshPhongMaterial({color:0xdce6e9,shininess:45});
      const glassMat=new THREE.MeshPhongMaterial({color:0x18394d,shininess:110,specular:0x9edff4});
      const darkMat=new THREE.MeshPhongMaterial({color:0x17232d});
      const hullShape=new THREE.Shape();hullShape.moveTo(5.2,0);hullShape.lineTo(3.8,1.15);hullShape.lineTo(-3.8,1.15);hullShape.lineTo(-4.5,.72);hullShape.lineTo(-4.5,-.72);hullShape.lineTo(-3.8,-1.15);hullShape.lineTo(3.8,-1.15);hullShape.closePath();
      const hull=new THREE.Mesh(new THREE.ExtrudeGeometry(hullShape,{depth:.75,bevelEnabled:true,bevelSegments:2,steps:1,bevelSize:.12,bevelThickness:.12}),hullMat);hull.position.z=-.15;g.add(hull);
      const deck=new THREE.Mesh(new THREE.BoxGeometry(6.9,1.75,.16),deckMat);deck.position.set(-.1,0,.72);g.add(deck);
      const cabin=new THREE.Mesh(new THREE.BoxGeometry(2.2,1.45,1.35),deckMat);cabin.position.set(-.65,0,1.42);g.add(cabin);
      const windscreen=new THREE.Mesh(new THREE.BoxGeometry(.12,1.18,.82),glassMat);windscreen.position.set(.52,0,1.52);g.add(windscreen);
      const roof=new THREE.Mesh(new THREE.BoxGeometry(2.45,1.62,.16),hullMat);roof.position.set(-.65,0,2.13);g.add(roof);
      [-.78,.78].forEach(y=>{const rail=new THREE.Mesh(new THREE.CylinderGeometry(.045,.045,5.8,8),deckMat);rail.rotation.z=Math.PI/2;rail.position.set(-.1,y,1.08);g.add(rail);});
      const bumper=new THREE.Mesh(new THREE.BoxGeometry(.22,2.1,.22),darkMat);bumper.position.set(-4.2,0,.72);g.add(bumper);
      const beacon=new THREE.Mesh(new THREE.SphereGeometry(.16,10,8),new THREE.MeshBasicMaterial({color:0xff3d35}));beacon.position.set(-.7,0,2.32);g.add(beacon);
      return g;
    };
    const boats=[0xff8b35,0x22c7b5,0xffcc45,0x42a5f5].map((color,i)=>{const g=makeCraft(color);g.userData.phase=i%2;scene.add(g);return g;});
    const makeTruck=()=>{
      const g=new THREE.Group(),white=new THREE.MeshPhongMaterial({color:0xe8edf0,shininess:45}),rescueRed=new THREE.MeshPhongMaterial({color:0xd52d35}),blue=new THREE.MeshPhongMaterial({color:0x1679bd}),glass=new THREE.MeshPhongMaterial({color:0x17384d,shininess:100}),rubber=new THREE.MeshPhongMaterial({color:0x151a20}),metal=new THREE.MeshPhongMaterial({color:0x9baab4});
      const chassis=new THREE.Mesh(new THREE.BoxGeometry(7.1,2.25,.55),metal);chassis.position.z=.9;g.add(chassis);
      const rear=new THREE.Mesh(new THREE.BoxGeometry(4.15,2.3,2.15),white);rear.position.set(-1.05,0,2.15);g.add(rear);
      const cab=new THREE.Mesh(new THREE.BoxGeometry(2.45,2.22,2.05),white);cab.position.set(2.25,0,2.05);g.add(cab);
      const windshield=new THREE.Mesh(new THREE.BoxGeometry(.1,1.85,1.18),glass);windshield.position.set(3.49,0,2.32);g.add(windshield);
      const stripe=new THREE.Mesh(new THREE.BoxGeometry(4.2,2.34,.22),rescueRed);stripe.position.set(-1.02,0,2.25);g.add(stripe);
      const sideStripe=new THREE.Mesh(new THREE.BoxGeometry(6.7,.045,.22),rescueRed);sideStripe.position.set(0,1.16,1.62);g.add(sideStripe);
      const roof=new THREE.Mesh(new THREE.BoxGeometry(1.3,1.15,.18),blue);roof.position.set(2.1,0,3.18);g.add(roof);
      const lightbar=new THREE.Mesh(new THREE.BoxGeometry(.85,.32,.18),new THREE.MeshBasicMaterial({color:0x35aaff}));lightbar.position.set(2.15,0,3.38);g.add(lightbar);
      [-2.35,2.15].forEach(x=>[-1.12,1.12].forEach(y=>{const wheel=new THREE.Mesh(new THREE.CylinderGeometry(.68,.68,.42,16),rubber);wheel.rotation.x=Math.PI/2;wheel.position.set(x,y,.72);g.add(wheel);const hub=new THREE.Mesh(new THREE.CylinderGeometry(.27,.27,.44,12),metal);hub.rotation.x=Math.PI/2;hub.position.set(x,y*1.01,.72);g.add(hub);}));
      return g;
    };
    const trucks=[0,1].map((_,i)=>{const g=makeTruck();g.userData.phase=0;scene.add(g);return g;});
    const makeHeli=()=>{
      const g=new THREE.Group(),bodyMat=new THREE.MeshPhongMaterial({color:0xf0f3f5,shininess:75}),blueMat=new THREE.MeshPhongMaterial({color:0x147eb5}),glassMat=new THREE.MeshPhongMaterial({color:0x17394e,shininess:120,specular:0x9ddcf2}),darkMat=new THREE.MeshPhongMaterial({color:0x202b35}),metalMat=new THREE.MeshPhongMaterial({color:0x9caab4});
      const fuselage=new THREE.Mesh(new THREE.SphereGeometry(1.8,24,16),bodyMat);fuselage.scale.set(1.65,.9,.82);g.add(fuselage);
      const nose=new THREE.Mesh(new THREE.SphereGeometry(.9,18,12),blueMat);nose.scale.set(.95,.92,.72);nose.position.x=2.1;g.add(nose);
      const cockpit=new THREE.Mesh(new THREE.SphereGeometry(.78,18,12),glassMat);cockpit.scale.set(.62,1.02,.83);cockpit.position.set(2.55,0,.28);g.add(cockpit);
      const tail=new THREE.Mesh(new THREE.CylinderGeometry(.18,.38,5.6,12),blueMat);tail.rotation.z=Math.PI/2;tail.position.x=-4.5;g.add(tail);
      const fin=new THREE.Mesh(new THREE.BoxGeometry(.95,.16,1.7),blueMat);fin.position.set(-6.8,0,.65);g.add(fin);
      const rotor=new THREE.Group(),bladeMat=new THREE.MeshPhongMaterial({color:0x202b35});
      for(let n=0;n<4;n++){const blade=new THREE.Mesh(new THREE.BoxGeometry(7.6,.16,.09),bladeMat);blade.rotation.z=n*Math.PI/2;blade.position.x=0;rotor.add(blade);}
      rotor.position.z=1.8;g.add(rotor);
      const mast=new THREE.Mesh(new THREE.CylinderGeometry(.13,.13,.85,10),metalMat);mast.position.z=1.35;g.add(mast);
      const tailRotor=new THREE.Group();for(let n=0;n<3;n++){const blade=new THREE.Mesh(new THREE.BoxGeometry(.13,1.65,.08),bladeMat);blade.rotation.x=n*Math.PI/3;tailRotor.add(blade);}tailRotor.position.set(-7.05,0,.65);g.add(tailRotor);
      [-1.4,1.25].forEach(x=>{const skid=new THREE.Mesh(new THREE.CylinderGeometry(.07,.07,4.6,8),darkMat);skid.rotation.z=Math.PI/2;skid.position.set(x,0,-1.25);g.add(skid);});
      [-1.1,1.1].forEach(y=>{const strut=new THREE.Mesh(new THREE.CylinderGeometry(.06,.06,1.25,8),metalMat);strut.position.set(-.6,y*.65,-.75);g.add(strut);});
      return {group:g,rotor,tailRotor};
    };
    const helicopters=[makeHeli(),makeHeli()];helicopters.forEach(h=>scene.add(h.group));
    // Illustrative 3D bridge decks, rails and piers across the training river corridor.
    const makeBridge=(lng,lat)=>{
      const group=new THREE.Group();
      const deckMat=new THREE.MeshBasicMaterial({color:0x8496a5}),railMat=new THREE.MeshBasicMaterial({color:0xd9e5ec}),pierMat=new THREE.MeshBasicMaterial({color:0x526575});
      const deck=new THREE.Mesh(new THREE.BoxGeometry(22,340,4),deckMat);deck.position.z=7;group.add(deck);
      [-10,10].forEach(x=>{const rail=new THREE.Mesh(new THREE.BoxGeometry(1.2,340,3),railMat);rail.position.set(x,0,10.5);group.add(rail);for(let y=-160;y<=160;y+=24){const post=new THREE.Mesh(new THREE.BoxGeometry(1.2,1.2,3),railMat);post.position.set(x,y,12);group.add(post);}});
      [-105,0,105].forEach(y=>{const pier=new THREE.Mesh(new THREE.BoxGeometry(8,9,16),pierMat);pier.position.set(0,y,-2);group.add(pier);});
      const p=toMercator(lng,lat,terrainHeight(lng,lat,2));group.position.set(p.x,p.y,p.z);group.scale.set(scale,-scale,scale);group.visible=false;scene.add(group);return group;
    };
    const bridges=[makeBridge(72.3590,34.7940),makeBridge(72.3867,34.7932)];
    const makeRescueTag=(emoji,label,color,offset=[0,-18])=>{const el=document.createElement('div');el.innerHTML='<span style="font-size:13px;line-height:1">'+emoji+'</span><span>'+label+'</span>';Object.assign(el.style,{display:'flex',alignItems:'center',gap:'4px',padding:'3px 6px',border:'1.5px solid '+color,borderRadius:'7px',background:'rgba(5,18,32,.97)',color:'#fff',font:'800 9px/1 Arial,sans-serif',letterSpacing:'.15px',whiteSpace:'nowrap',boxShadow:'0 2px 7px rgba(0,0,0,.55)',pointerEvents:'none'});const m=new maplibregl.Marker({element:el,anchor:'center',offset:[0,0]}).setLngLat([72.35,34.80]).addTo(map);m._rescueOffset=offset;m.getElement().style.display='none';return m;};
    let rescueLabelBoxes=[];
    const placeRescueTag=(tag,lng,lat)=>{
      const point=map.project([lng,lat]),el=tag.getElement(),box=map.getContainer();
      const w=box.clientWidth,h=box.clientHeight,dx=tag._rescueOffset?.[0]||0,dy=tag._rescueOffset?.[1]||0;
      const halfW=(el.offsetWidth||90)/2,halfH=(el.offsetHeight||24)/2;
      const candidates=[[dx,dy],[dx,dy-34],[dx,dy+34],[-dx,dy],[dx*.55,dy-62],[dx*.55,dy+62],[0,dy-82],[0,dy+82]];
      let chosen=null;
      for(const [ox,oy] of candidates){
        const x=Math.max(halfW+8,Math.min(w-halfW-8,point.x+ox));
        const y=Math.max(halfH+8,Math.min(h-halfH-8,point.y+oy));
        const rect={left:x-halfW-5,right:x+halfW+5,top:y-halfH-4,bottom:y+halfH+4};
        const overlaps=rescueLabelBoxes.some(other=>!(rect.right<other.left||rect.left>other.right||rect.bottom<other.top||rect.top>other.bottom));
        if(!overlaps){chosen={x,y,rect};break;}
      }
      if(!chosen){
        const x=Math.max(halfW+8,Math.min(w-halfW-8,point.x+dx));
        const y=Math.max(halfH+8,Math.min(h-halfH-8,point.y+dy));
        chosen={x,y,rect:{left:x-halfW-5,right:x+halfW+5,top:y-halfH-4,bottom:y+halfH+4}};
      }
      rescueLabelBoxes.push(chosen.rect);
      tag.setLngLat(map.unproject([chosen.x,chosen.y]));
    };
    const boatTags=[makeRescueTag('🚤','BOATS 1 + 3','#ff963d',[-105,-34]),makeRescueTag('🚤','BOATS 2 + 4','#ffcc45',[105,-34])];
    const heliTags=[makeRescueTag('🚁','AIR 1','#54d9ff',[-58,-82]),makeRescueTag('🚁','AIR 2','#54d9ff',[58,-82])];
    const truckTags=[makeRescueTag('🚙','GROUND 1','#42d69a',[-110,48]),makeRescueTag('🚙','GROUND 2','#42d69a',[110,48])];
    const allRescueTags=[...boatTags,...heliTags,...truckTags];
    // Training-only landslide debris animation: rocks tumble down a fixed illustrative slope.
    const landslideGroup=new THREE.Group();scene.add(landslideGroup);landslideGroup.visible=false;
    const landslideDust=new THREE.Group();scene.add(landslideDust);landslideDust.visible=false;
    const slidePath=[[72.3440,34.8040,0],[72.3460,34.8024,0],[72.3480,34.8006,0],[72.3505,34.7987,0],[72.3530,34.7965,0],[72.3555,34.7946,0]];
    const debris=[];
    const rockMaterials=[0x786c60,0x9b8b79,0x5d6266,0xb0a08d].map(color=>new THREE.MeshStandardMaterial({color,roughness:1}));
    for(let i=0;i<34;i++){
      const radius=0.85+(i%6)*0.28;
      const rockGeometries=[
        new THREE.DodecahedronGeometry(radius,0),
        new THREE.IcosahedronGeometry(radius*1.08,0),
        new THREE.OctahedronGeometry(radius*1.12,0),
        new THREE.TetrahedronGeometry(radius*1.18,0)
      ];
      const rock=new THREE.Mesh(rockGeometries[i%rockGeometries.length],rockMaterials[i%rockMaterials.length]);
      rock.userData={phase:i/34,spin:1.1+(i%7)*0.31,side:(((i*13)%19)-9)*0.000075,tilt:(i%5)*0.28,
        settleLng:(((i*17)%13)-6)*0.00022,settleLat:(((i*23)%15)-7)*0.00016,
        settleAlong:0.60+(((i*19)%29)/29)*0.36};
      landslideGroup.add(rock);debris.push(rock);
    }
    // Smaller fragments spread around the boulder field to create a broad, settled debris apron.
    const fragments=[];
    const fragmentMaterials=[0x655d54,0x887969,0xa09382].map(color=>new THREE.MeshStandardMaterial({color,roughness:1}));
    for(let i=0;i<46;i++){
      const radius=0.18+(i%4)*0.10;
      const geometry=i%2?new THREE.TetrahedronGeometry(radius,0):new THREE.OctahedronGeometry(radius,0);
      const fragment=new THREE.Mesh(geometry,fragmentMaterials[i%fragmentMaterials.length]);
      fragment.userData={phase:(i%34)/34,spin:1.8+(i%6)*0.4,
        settleLng:(((i*11)%19)-9)*0.00020,settleLat:(((i*7)%17)-8)*0.00015,
        settleAlong:0.58+(((i*13)%37)/37)*0.40,tilt:(i%7)*0.31};
      landslideGroup.add(fragment);fragments.push(fragment);
    }
    const dustMaterial=new THREE.MeshBasicMaterial({color:0xb6a18b,transparent:true,opacity:0.17,depthWrite:false});
    const dustPuffs=[];
    for(let i=0;i<16;i++){
      const puff=new THREE.Mesh(new THREE.SphereGeometry(1.8+(i%4)*0.55,8,6),dustMaterial.clone());
      puff.userData={phase:i/16};landslideDust.add(puff);dustPuffs.push(puff);
    }
    const slidePoint=(t,side=0)=>{
      const scaled=Math.max(0,Math.min(0.9999,t))*(slidePath.length-1),idx=Math.floor(scaled),mix=scaled-idx,a=slidePath[idx],b=slidePath[idx+1];
      const lng=a[0]+(b[0]-a[0])*mix,lat=a[1]+(b[1]-a[1])*mix;
      return {lng:lng+side,lat,heading:Math.atan2(b[1]-a[1],(b[0]-a[0])*Math.cos(34.8*Math.PI/180))};
    };
    let landslideRunning=false,landslideStartAt=0;
    // Illustrative wildfire flames and smoke for the fire-response training scenario.
    const fireGroup=new THREE.Group();scene.add(fireGroup);fireGroup.visible=false;
    // Distribute training fire points across the full illustrative red perimeter polygon.
    const firePerimeter=[[72.350,34.800],[72.355,34.798],[72.360,34.801],[72.359,34.806],[72.353,34.807],[72.350,34.800]];
    const pointInsideFirePerimeter=(x,y)=>{
      let inside=false;
      for(let i=0,j=firePerimeter.length-1;i<firePerimeter.length;j=i++){
        const xi=firePerimeter[i][0],yi=firePerimeter[i][1],xj=firePerimeter[j][0],yj=firePerimeter[j][1];
        const crosses=((yi>y)!==(yj>y))&&(x<(xj-xi)*(y-yi)/(yj-yi+1e-12)+xi);
        if(crosses)inside=!inside;
      }
      return inside;
    };
    const fireSites=[];
    for(let row=0;row<6;row++){
      for(let col=0;col<7;col++){
        const lng=72.3507+col*0.00145+(row%2)*0.00048;
        const lat=34.7990+row*0.00145;
        if(pointInsideFirePerimeter(lng,lat))fireSites.push([lng,lat]);
      }
    }
    const flameMeshes=[],smokeMeshes=[];
    const flameMaterials=[
      new THREE.MeshBasicMaterial({color:0xd8280a,transparent:true,opacity:0.7,depthWrite:false,blending:THREE.AdditiveBlending}),
      new THREE.MeshBasicMaterial({color:0xff8a14,transparent:true,opacity:0.62,depthWrite:false,blending:THREE.AdditiveBlending}),
      new THREE.MeshBasicMaterial({color:0xffd24a,transparent:true,opacity:0.55,depthWrite:false,blending:THREE.AdditiveBlending})
    ];
    fireSites.forEach((site,index)=>{
      for(let layerIndex=0;layerIndex<2;layerIndex++){
        const geometry=new THREE.ConeGeometry(layerIndex===0?1.15:0.72,layerIndex===0?3.6:2.35,8);
        geometry.rotateX(Math.PI/2);
        const flame=new THREE.Mesh(geometry,flameMaterials[layerIndex]);
        flame.userData={site,index,layerIndex,phase:index*1.7+layerIndex*0.9};
        fireGroup.add(flame);flameMeshes.push(flame);
      }
    });
    const smokeMaterial=new THREE.MeshStandardMaterial({color:0x2f3034,transparent:true,opacity:0.34,roughness:1,depthWrite:false});
    for(let i=0;i<18;i++){
      const puff=new THREE.Mesh(new THREE.SphereGeometry(5.5+(i%4)*1.6,8,7),smokeMaterial.clone());
      puff.userData={phase:i/18,siteIndex:(i*3)%fireSites.length};fireGroup.add(puff);smokeMeshes.push(puff);
    }
    // Glowing embers that drift up and away on the wind.
    const emberMat=new THREE.MeshBasicMaterial({color:0xffa53a,transparent:true,opacity:0.9,depthWrite:false,blending:THREE.AdditiveBlending});
    const emberMeshes=[];
    for(let i=0;i<70;i++){
      const ember=new THREE.Mesh(new THREE.SphereGeometry(0.5,5,4),emberMat);
      ember.userData={phase:(i*0.618)%1,siteIndex:(i*5)%fireSites.length,drift:0.6+(i%5)*0.25,speed:0.18+(i%7)*0.03};
      fireGroup.add(ember);emberMeshes.push(ember);
    }
    let fireRunning=false,fireStartAt=0;
    // Training-only building-collapse animation at the fictional marked collapse site.
    const collapseCenter=[72.3705,34.7975];
    const collapseOrigin=toMercator(collapseCenter[0],collapseCenter[1],terrainHeight(collapseCenter[0],collapseCenter[1],0.5));
    const collapseGroup=new THREE.Group();scene.add(collapseGroup);collapseGroup.visible=false;
    collapseGroup.position.set(collapseOrigin.x,collapseOrigin.y,collapseOrigin.z);
    const collapseVisualScale=2.8;
    collapseGroup.scale.set(scale*collapseVisualScale,-scale*collapseVisualScale,scale*collapseVisualScale);
    const structureGroup=new THREE.Group();collapseGroup.add(structureGroup);
    const concreteMat=new THREE.MeshStandardMaterial({color:0x9b9b91,roughness:0.95,transparent:true,opacity:1});
    const darkConcreteMat=new THREE.MeshStandardMaterial({color:0x656a6c,roughness:1});
    const windowMat=new THREE.MeshStandardMaterial({color:0x344b59,roughness:0.5,metalness:0.1});
    // Much larger, clearly visible 3D training building (approx. 5x footprint and height).
    const baseBuilding=new THREE.Mesh(new THREE.BoxGeometry(58,44,78),concreteMat);
    baseBuilding.position.set(0,0,39);structureGroup.add(baseBuilding);
    const roof=new THREE.Mesh(new THREE.BoxGeometry(60,46,3.2),darkConcreteMat);roof.position.set(0,0,79.5);structureGroup.add(roof);
    for(let floor=0;floor<5;floor++){
      for(let col=-2;col<=2;col++){
        const windowMesh=new THREE.Mesh(new THREE.BoxGeometry(7.2,0.35,7.2),windowMat);
        windowMesh.position.set(col*10.5,-22.2,8+floor*14.8);structureGroup.add(windowMesh);
      }
    }
    // Visible floor slabs and side-wall bands give the structure readable scale.
    for(let floor=1;floor<5;floor++){
      const slab=new THREE.Mesh(new THREE.BoxGeometry(59,45,1.8),darkConcreteMat);
      slab.position.set(0,0,floor*15.6);structureGroup.add(slab);
    }
    const collapseDebris=[];
    const debrisMaterials=[concreteMat,darkConcreteMat,new THREE.MeshStandardMaterial({color:0xb2aa9b,roughness:1})];
    for(let i=0;i<44;i++){
      const w=2.8+(i%4)*1.8,h=1.8+(i%3)*1.5,d=2.5+(i%5)*1.6;
      const chunk=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),debrisMaterials[i%debrisMaterials.length]);
      chunk.userData={startX:((i*17)%55)-27,startY:((i*11)%41)-20,startZ:8+((i*7)%65),
        endX:(((i*19)%49)-24)*1.45,endY:(((i*13)%43)-21)*1.35,
        delay:(i%10)*0.13,duration:1.6+(i%5)*0.22,spin:1.2+(i%7)*0.4,rot:(i*37)%6};
      collapseGroup.add(chunk);collapseDebris.push(chunk);chunk.visible=false;
    }
    const collapseDust=[];
    const collapseDustMat=new THREE.MeshStandardMaterial({color:0x9b958b,transparent:true,opacity:0.2,roughness:1,depthWrite:false});
    for(let i=0;i<18;i++){
      const puff=new THREE.Mesh(new THREE.SphereGeometry(7+(i%4)*3.2,10,8),collapseDustMat.clone());
      puff.userData={phase:i/18,side:((i%6)-3)*3};collapseGroup.add(puff);collapseDust.push(puff);
    }
    let collapseRunning=false,collapseStartAt=0;
    // Road-accident training: two detailed vehicles, impact, debris and roadside dust.
    const accidentCenter=[72.3602,34.7717];
    const accidentOrigin=toMercator(accidentCenter[0],accidentCenter[1],terrainHeight(accidentCenter[0],accidentCenter[1],1));
    const accidentGroup=new THREE.Group();scene.add(accidentGroup);accidentGroup.visible=false;
    accidentGroup.position.set(accidentOrigin.x,accidentOrigin.y,accidentOrigin.z);
    const accidentVisualScale=8.5;
    accidentGroup.scale.set(scale*accidentVisualScale,-scale*accidentVisualScale,scale*accidentVisualScale);
    const carMaterials=[
      new THREE.MeshStandardMaterial({color:0x1769aa,metalness:0.35,roughness:0.34,emissive:0x082c50,emissiveIntensity:0.45,depthTest:false,depthWrite:false}),
      new THREE.MeshStandardMaterial({color:0xe1e6eb,metalness:0.35,roughness:0.3,emissive:0x343a42,emissiveIntensity:0.32,depthTest:false,depthWrite:false}),
      new THREE.MeshStandardMaterial({color:0x17212b,metalness:0.15,roughness:0.25,depthTest:false,depthWrite:false}),
      new THREE.MeshStandardMaterial({color:0xffe3a1,emissive:0xffa52e,emissiveIntensity:1.2,depthTest:false,depthWrite:false}),
      new THREE.MeshStandardMaterial({color:0xe52b23,emissive:0x6e0804,emissiveIntensity:0.8,depthTest:false,depthWrite:false})
    ];
    // Detailed car: bevelled extruded body, glass greenhouse, tyres with rims, lights, bumpers,
    // mirrors and a soft contact shadow. renderOrder keeps the parts layered correctly because
    // these overlay materials do not use the depth buffer.
    const glassMat=new THREE.MeshStandardMaterial({color:0x14222f,metalness:0.85,roughness:0.08,transparent:true,opacity:0.9,emissive:0x0a1620,emissiveIntensity:0.5,depthTest:false,depthWrite:false});
    const tyreMat=new THREE.MeshStandardMaterial({color:0x0e0f11,roughness:0.95,metalness:0.0,depthTest:false,depthWrite:false});
    const rimMat=new THREE.MeshStandardMaterial({color:0xcfd5db,metalness:0.9,roughness:0.25,emissive:0x2a2f35,emissiveIntensity:0.4,depthTest:false,depthWrite:false});
    const trimMat=new THREE.MeshStandardMaterial({color:0x1b1d20,roughness:0.6,metalness:0.2,depthTest:false,depthWrite:false});
    const plateMat=new THREE.MeshStandardMaterial({color:0xf3f1e4,roughness:0.5,emissive:0x555548,emissiveIntensity:0.4,depthTest:false,depthWrite:false});
    const carShadowMat=new THREE.MeshBasicMaterial({color:0x000000,transparent:true,opacity:0.38,depthTest:false,depthWrite:false});
    const profileGeometry=(pts,width,bevel)=>{
      const shape=new THREE.Shape();
      pts.forEach((p,i)=>i?shape.lineTo(p[0],p[1]):shape.moveTo(p[0],p[1]));
      shape.closePath();
      const g=new THREE.ExtrudeGeometry(shape,{depth:width-bevel*2,bevelEnabled:true,bevelThickness:bevel,bevelSize:bevel,bevelSegments:2,curveSegments:4});
      g.translate(0,0,-(width-bevel*2)/2);   // centre across the car width
      g.rotateX(Math.PI/2);                  // shape x = length, shape y -> height (proper rotation, keeps face winding)
      return g;
    };
    const buildTrainingCar=(paint)=>{
      const car=new THREE.Group();
      const part=(mesh,order)=>{mesh.renderOrder=order;car.add(mesh);return mesh;};
      const shadow=part(new THREE.Mesh(new THREE.BoxGeometry(5.5,2.3,0.02),carShadowMat),1);shadow.position.z=0.04;
      for(const x of [-1.6,1.6])for(const y of [-1.0,1.0]){
        const tyre=part(new THREE.Mesh(new THREE.CylinderGeometry(0.42,0.42,0.3,18),tyreMat),2);
        tyre.rotation.x=Math.PI/2;tyre.position.set(x,y,0.42);
        const rim=part(new THREE.Mesh(new THREE.CylinderGeometry(0.27,0.27,0.32,12),rimMat),3);
        rim.rotation.x=Math.PI/2;rim.position.set(x,y*1.01,0.42);
      }
      const body=part(new THREE.Mesh(profileGeometry([[-2.45,0.45],[2.45,0.45],[2.55,0.72],[2.42,0.98],[1.25,1.1],[-1.55,1.12],[-2.38,1.04],[-2.55,0.78]],1.95,0.1),paint),4);
      const glass=part(new THREE.Mesh(profileGeometry([[-1.5,1.1],[-1.05,1.72],[0.5,1.72],[1.2,1.12]],1.72,0.05),glassMat),5);
      const roof=part(new THREE.Mesh(new THREE.BoxGeometry(1.5,1.62,0.09),paint),6);roof.position.set(-0.28,0,1.76);
      for(const x of [-0.45,0.12]){const pillar=part(new THREE.Mesh(new THREE.BoxGeometry(0.1,1.78,0.62),paint),6);pillar.position.set(x,0,1.44);}
      const front=[];
      const frontBumper=part(new THREE.Mesh(new THREE.BoxGeometry(0.2,1.98,0.26),trimMat),7);frontBumper.position.set(2.52,0,0.58);front.push(frontBumper);
      const rearBumper=part(new THREE.Mesh(new THREE.BoxGeometry(0.2,1.98,0.26),trimMat),7);rearBumper.position.set(-2.5,0,0.58);
      const grille=part(new THREE.Mesh(new THREE.BoxGeometry(0.08,1.0,0.2),trimMat),8);grille.position.set(2.56,0,0.86);front.push(grille);
      for(const y of [-0.7,0.7]){
        const head=part(new THREE.Mesh(new THREE.BoxGeometry(0.1,0.42,0.17),carMaterials[3]),9);head.position.set(2.56,y,0.98);front.push(head);
        const tail=part(new THREE.Mesh(new THREE.BoxGeometry(0.1,0.42,0.17),carMaterials[4]),9);tail.position.set(-2.58,y,0.98);
      }
      for(const y of [-1.07,1.07]){const mirror=part(new THREE.Mesh(new THREE.BoxGeometry(0.22,0.14,0.14),paint),8);mirror.position.set(0.95,y,1.28);}
      const plate=part(new THREE.Mesh(new THREE.BoxGeometry(0.04,0.55,0.16),plateMat),9);plate.position.set(2.6,0,0.7);front.push(plate);
      car.userData={body,front,frontHome:front.map(m=>m.position.x)};
      return car;
    };
    // Dark tyre marks laid down while car A brakes before the impact.
    const skidMat=new THREE.MeshBasicMaterial({color:0x08090a,transparent:true,opacity:0,depthTest:false,depthWrite:false});
    const skidMarks=[-0.75,0.75].map(y=>{const m=new THREE.Mesh(new THREE.BoxGeometry(11,0.24,0.02),skidMat.clone());m.position.set(-7.5,y,0.06);m.renderOrder=0;accidentGroup.add(m);return m;});
    const accidentCarA=buildTrainingCar(carMaterials[0]),accidentCarB=buildTrainingCar(carMaterials[1]);
    accidentGroup.add(accidentCarA,accidentCarB);
    const accidentDebris=[];
    const debrisMat=new THREE.MeshStandardMaterial({color:0x55585d,metalness:0.35,roughness:0.75,depthTest:false,depthWrite:false});
    for(let i=0;i<16;i++){
      const piece=new THREE.Mesh(new THREE.BoxGeometry(0.25+(i%3)*0.22,0.16+(i%2)*0.18,0.12+(i%4)*0.1),debrisMat);
      piece.userData={angle:i*2.399,speed:3.5+(i%5)*1.8,spin:2+(i%4)*1.4};accidentGroup.add(piece);accidentDebris.push(piece);
    }
    const accidentDust=[];
    for(let i=0;i<12;i++){
      const puff=new THREE.Mesh(new THREE.SphereGeometry(1.2+(i%3)*0.5,8,7),collapseDustMat.clone());
      puff.userData={phase:i/12,side:((i%5)-2)*1.5};accidentGroup.add(puff);accidentDust.push(puff);
    }
    let accidentRunning=false,accidentStartAt=0;
    // Security-response training scene: animated checkpoint barriers, warning beacons and radar pulses.
    const securityCenter=[72.35515,34.7750];
    const securityOrigin=toMercator(securityCenter[0],securityCenter[1],terrainHeight(securityCenter[0],securityCenter[1],2));
    const securityGroup=new THREE.Group();scene.add(securityGroup);securityGroup.visible=false;
    securityGroup.position.set(securityOrigin.x,securityOrigin.y,securityOrigin.z);
    const securityVisualScale=8.5;
    securityGroup.scale.set(scale*securityVisualScale,-scale*securityVisualScale,scale*securityVisualScale);
    const securityBlue=new THREE.MeshBasicMaterial({color:0x168bff,depthTest:false,depthWrite:false});
    const securityDark=new THREE.MeshBasicMaterial({color:0x172b3b,depthTest:false,depthWrite:false});
    const securityWhite=new THREE.MeshBasicMaterial({color:0xe8f3ff,depthTest:false,depthWrite:false});
    const securityRed=new THREE.MeshBasicMaterial({color:0xff334f,depthTest:false,depthWrite:false});
    const securityAmber=new THREE.MeshBasicMaterial({color:0xffc247,depthTest:false,depthWrite:false});
    const securityBarriers=[];
    for(let i=0;i<3;i++){
      const barrier=new THREE.Group();
      const base=new THREE.Mesh(new THREE.BoxGeometry(13,1.2,1.15),securityDark);base.position.z=0.75;barrier.add(base);
      const stripe=new THREE.Mesh(new THREE.BoxGeometry(12.7,0.12,0.82),securityWhite);stripe.position.set(0,-0.08,1.05);barrier.add(stripe);
      const postA=new THREE.Mesh(new THREE.BoxGeometry(0.8,1.5,1.8),securityBlue);postA.position.set(-5.5,0,0.9);barrier.add(postA);
      const postB=postA.clone();postB.position.x=5.5;barrier.add(postB);
      barrier.position.set(-13+i*13, -8+(i%2)*16,0);securityGroup.add(barrier);securityBarriers.push(barrier);
    }
    const securityBeacon=new THREE.Mesh(new THREE.SphereGeometry(1.5,14,10),securityRed);securityBeacon.position.set(0,0,5);securityGroup.add(securityBeacon);
    const securityBeaconGlow=new THREE.Mesh(new THREE.SphereGeometry(2.6,12,8),new THREE.MeshBasicMaterial({color:0xff334f,transparent:true,opacity:0.22,depthTest:false,depthWrite:false}));securityBeaconGlow.position.copy(securityBeacon.position);securityGroup.add(securityBeaconGlow);
    const securityRadar=[];
    for(let i=0;i<3;i++){
      const ring=new THREE.Mesh(new THREE.RingGeometry(8,8.8,64),new THREE.MeshBasicMaterial({color:0x38bdf8,transparent:true,opacity:0.7,side:THREE.DoubleSide,depthTest:false,depthWrite:false}));
      ring.position.z=0.35+i*0.04;securityGroup.add(ring);securityRadar.push(ring);
    }

    // Scenario-specific emergency response fleets. Units are training assets, parked around each incident.
    const responseFleetGroups={};
    const responseFleetSpecs={
      landslide:{center:[72.3505,34.7987],factor:4.2,units:['ambulance','fire','helicopter','police']},
      earthquake:{center:[72.3600,34.7970],factor:4.2,units:['helicopter','helicopter','helicopter','helicopter']},
      fire:{center:[72.3550,34.8020],factor:4.2,units:['fire','fire','ambulance','helicopter']},
      collapse:{center:collapseCenter,factor:collapseVisualScale,units:['ambulance','fire','police','helicopter']},
      accident:{center:accidentCenter,factor:accidentVisualScale,units:['ambulance','police','fire','helicopter']},
      security:{center:securityCenter,factor:securityVisualScale,units:['police','police','ambulance','helicopter']}
    };
    const responseColors={ambulance:0xf4f7fb,fire:0xd9232e,police:0x183b70,helicopter:0x263746};
    const makeResponseVehicle=(kind)=>{
      const unit=new THREE.Group();
      const paint=new THREE.MeshStandardMaterial({color:responseColors[kind],roughness:0.55,metalness:0.18,depthTest:false,depthWrite:false});
      const dark=new THREE.MeshStandardMaterial({color:0x17212b,roughness:0.7,depthTest:false,depthWrite:false});
      const glass=new THREE.MeshStandardMaterial({color:0x8ed5ed,metalness:0.15,roughness:0.2,depthTest:false,depthWrite:false});
      const body=new THREE.Mesh(new THREE.BoxGeometry(7.5,3.5,2.5),paint);body.position.z=2.0;unit.add(body);
      const cabin=new THREE.Mesh(new THREE.BoxGeometry(3.3,3.1,2.0),glass);cabin.position.set(-0.7,0,4.0);unit.add(cabin);
      const roof=new THREE.Mesh(new THREE.BoxGeometry(3.5,3.2,0.35),paint);roof.position.set(-0.7,0,5.0);unit.add(roof);
      for(const x of [-2.5,2.5])for(const y of [-1.9,1.9]){
        const wheel=new THREE.Mesh(new THREE.CylinderGeometry(0.9,0.9,0.5,10),dark);wheel.rotation.x=Math.PI/2;wheel.position.set(x,y,0.95);unit.add(wheel);
      }
      const beaconMat=new THREE.MeshBasicMaterial({color:kind==='police'?0x258bff:0xff3030,depthTest:false,depthWrite:false});
      const beacon=new THREE.Mesh(new THREE.BoxGeometry(2.2,0.8,0.55),beaconMat);beacon.position.set(-0.6,0,5.35);unit.add(beacon);
      if(kind==='helicopter'){
        const rotor=new THREE.Mesh(new THREE.BoxGeometry(0.5,13,0.18),dark);rotor.position.z=6.4;unit.add(rotor);
        const rotor2=new THREE.Mesh(new THREE.BoxGeometry(13,0.5,0.18),dark);rotor2.position.z=6.4;unit.add(rotor2);
        const tail=new THREE.Mesh(new THREE.BoxGeometry(4,0.8,0.8),paint);tail.position.x=-5.2;unit.add(tail);
        unit.userData.rotor=rotor;unit.userData.rotor2=rotor2;
      }
      unit.userData.kind=kind;return unit;
    };
    Object.entries(responseFleetSpecs).forEach(([scenario,spec])=>{
      const origin=toMercator(spec.center[0],spec.center[1],terrainHeight(spec.center[0],spec.center[1],1));
      const fleet=new THREE.Group();scene.add(fleet);fleet.visible=false;
      fleet.position.set(origin.x,origin.y,origin.z);
      const visualScale=scale*spec.factor;
      fleet.scale.set(visualScale,-visualScale,visualScale);
      const offsets=[[-28,-24],[28,-24],[-28,24],[28,24]];
      spec.units.forEach((kind,index)=>{
        const vehicle=makeResponseVehicle(kind);
        // Road-accident response vehicles use the same visual footprint as the two crash cars.
        if(scenario==='accident')vehicle.scale.set(0.68,0.68,0.45);
        if(scenario==='earthquake'&&kind==='helicopter')vehicle.scale.set(1.85,1.85,1.65);
        vehicle.position.set(offsets[index][0],offsets[index][1],kind==='helicopter'?30:0);
        vehicle.rotation.z=[0,Math.PI,Math.PI/2,-Math.PI/2][index];
        vehicle.userData.pathPhase=index*Math.PI/2;
        vehicle.userData.pathRadiusX=scenario==='earthquake'?112:(scenario==='fire'?180:(kind==='helicopter'?43:34));
        vehicle.userData.pathRadiusY=scenario==='earthquake'?86:(scenario==='fire'?180:(kind==='helicopter'?32:25));
        vehicle.userData.moveSpeed=kind==='helicopter'?0.42:0.19+(index%2)*0.035;
        fleet.add(vehicle);
      });
      responseFleetGroups[scenario]=fleet;
    });
    let securityRunning=false,securityStartAt=0;
    let renderer=null,running=false,startAt=0,rise=0,lastWidthUpdate=0;
    const layer={
      id:'rescueiq-three-disaster',type:'custom',renderingMode:'3d',
      onAdd(_map,gl){renderer=new THREE.WebGLRenderer({canvas:map.getCanvas(),context:gl,antialias:true});renderer.autoClear=false;renderer.setPixelRatio(1);},
      render(_gl,matrix){
        if(!renderer)return;
        if(landslideRunning){
          const elapsed=(performance.now()-landslideStartAt)/1000;
          const animateDebrisPiece=(rock,index,isFragment=false)=>{
            const data=rock.userData;
            const rawProgress=elapsed*(isFragment?0.13:0.105)+data.phase;
            const settled=rawProgress>=1;
            const progress=settled?data.settleAlong:Math.min(1,rawProgress);
            const point=slidePoint(progress,settled?0:data.side||0);
            const lng=point.lng+(settled?data.settleLng:0);
            const lat=point.lat+(settled?data.settleLat:0);
            const bob=settled?0:Math.sin(elapsed*5+index)*0.55;
            const merc=toMercator(lng,lat,terrainHeight(lng,lat,settled?0.8:2.0+bob));
            rock.position.set(merc.x,merc.y,merc.z);
            if(settled){
              rock.rotation.set(data.tilt*0.3,(index%3)*0.18,((index*47)%360)*Math.PI/180);
            }else{
              rock.rotation.set(elapsed*data.spin+data.tilt,elapsed*data.spin*0.7,point.heading+elapsed*data.spin*1.25);
            }
            const base=isFragment?scale*(4.2+(index%4)*1.1):scale*(13+(index%5)*2.8);
            rock.scale.set(base*(0.82+(index%3)*0.16),-base*(0.72+(index%4)*0.13),base*(0.78+(index%2)*0.28));
          };
          debris.forEach((rock,index)=>animateDebrisPiece(rock,index,false));
          fragments.forEach((rock,index)=>animateDebrisPiece(rock,index,true));
          dustPuffs.forEach((puff,index)=>{
            const progress=(elapsed*0.075+puff.userData.phase)%1,point=slidePoint(progress,((index%5)-2)*0.00012);
            const merc=toMercator(point.lng,point.lat,terrainHeight(point.lng,point.lat,7+(index%4)*2));
            puff.position.set(merc.x,merc.y,merc.z);const puffScale=scale*(18+((elapsed*3+index)%7)*3.5);
            puff.scale.set(puffScale,-puffScale,puffScale);puff.material.opacity=0.10+0.10*(0.5+0.5*Math.sin(elapsed*2+index));
          });
          map.triggerRepaint();
        }
        if(fireRunning){
          const elapsed=(performance.now()-fireStartAt)/1000;
          flameMeshes.forEach((flame)=>{
            const d=flame.userData,site=fireSites[d.index],flicker=0.78+0.22*Math.sin(elapsed*9+d.phase);
            const merc=toMercator(site[0],site[1],terrainHeight(site[0],site[1],1.5));
            flame.position.set(merc.x,merc.y,merc.z);
            flame.rotation.set(Math.sin(elapsed*5+d.phase)*0.16,Math.cos(elapsed*4+d.phase)*0.12,Math.sin(elapsed*7+d.phase)*0.22);
            const size=scale*(d.layerIndex===0?13:d.layerIndex===1?9.5:6.8)*flicker;
            flame.scale.set(scale*(d.layerIndex===0?15:9.5),scale*(d.layerIndex===0?15:9.5),scale*(d.layerIndex===0?27:17)*flicker);
          });
          smokeMeshes.forEach((puff,index)=>{
            const d=puff.userData,site=fireSites[d.siteIndex],cycle=(elapsed*0.16+d.phase)%1;
            const lng=site[0]+Math.sin(elapsed*0.8+index)*0.00010+cycle*0.00018;
            const lat=site[1]+cycle*0.00013;
            const merc=toMercator(lng,lat,terrainHeight(lng,lat,24+cycle*105));
            puff.position.set(merc.x,merc.y,merc.z);
            const size=scale*(10+cycle*16);
            puff.scale.set(size,size,size);
            puff.material.opacity=0.20*(1-cycle)* (0.8+0.2*Math.sin(elapsed*2+index));
          });
          emberMeshes.forEach((ember,index)=>{
            const d=ember.userData,site=fireSites[d.siteIndex],cycle=(elapsed*d.speed+d.phase)%1;
            const lng=site[0]+Math.sin(elapsed*1.3+index)*0.00004+cycle*0.00016*d.drift;
            const lat=site[1]+Math.cos(elapsed*1.1+index)*0.00003+cycle*0.00006;
            const merc=toMercator(lng,lat,terrainHeight(lng,lat,6+cycle*70));
            ember.position.set(merc.x,merc.y,merc.z);
            const size=scale*(0.9+0.6*Math.sin(elapsed*14+index))*(1-cycle*0.7);
            ember.scale.set(size,size,size);
            ember.visible=size>0;
          });
          map.triggerRepaint();
        }
        let responseFleetAnimating=false;
        Object.values(responseFleetGroups).forEach(fleet=>{
          if(!fleet.visible)return;
          responseFleetAnimating=true;
          const elapsed=(performance.now()-(fleet.userData.startedAt||performance.now()))/1000;
          fleet.children.forEach(vehicle=>{
            const phase=elapsed*vehicle.userData.moveSpeed+vehicle.userData.pathPhase;
            const x=vehicle.userData.pathRadiusX*Math.cos(phase);
            const y=vehicle.userData.pathRadiusY*Math.sin(phase);
            vehicle.position.set(x,y,vehicle.userData.kind==='helicopter'?30+Math.sin(elapsed*1.4+vehicle.userData.pathPhase)*3:0);
            vehicle.rotation.z=Math.atan2(vehicle.userData.pathRadiusY*Math.cos(phase),-vehicle.userData.pathRadiusX*Math.sin(phase));
            if(vehicle.userData.rotor){
              vehicle.userData.rotor.rotation.z=performance.now()*0.028;
              vehicle.userData.rotor2.rotation.z=performance.now()*0.028;
            }
          });
        });
        if(responseFleetAnimating)map.triggerRepaint();
        if(securityRunning){
          const elapsed=(performance.now()-securityStartAt)/1000;
          const pulse=(elapsed*0.34)%1;
          securityRadar.forEach((ring,index)=>{
            const phase=(pulse+index/3)%1;
            const radius=0.7+phase*4.6;
            ring.scale.set(radius,radius,1);
            ring.material.opacity=0.72*(1-phase);
          });
          const flash=Math.sin(elapsed*7)>0;
          securityBeacon.material=flash?securityRed:securityAmber;
          securityBeaconGlow.material.opacity=flash?0.32:0.12;
          securityBarriers.forEach((barrier,index)=>{
            barrier.rotation.z=(index===1?1:-1)*Math.sin(elapsed*1.7+index)*0.035;
          });
          map.triggerRepaint();
        }
        if(accidentRunning){
          const elapsed=(performance.now()-accidentStartAt)/1000;
          const approach=Math.min(1,elapsed/1.65),impact=Math.max(0,Math.min(1,(elapsed-1.65)/0.42));
          const settle=Math.max(0,Math.min(1,(elapsed-2.07)/1.1));
          accidentCarA.position.set(-13+13*approach,0,0.15+Math.sin(approach*Math.PI)*0.55);
          accidentCarB.position.set(13-13*approach,0,0.15+Math.sin(approach*Math.PI)*0.42);
          accidentCarA.rotation.z=impact*0.18+settle*0.10;
          accidentCarB.rotation.z=Math.PI-impact*0.32-settle*0.18;
          accidentCarA.rotation.y=impact*0.16;accidentCarB.rotation.y=-impact*0.12;
          [accidentCarA,accidentCarB].forEach(car=>{const u=car.userData;
            u.body.scale.x=1-0.07*impact;u.front.forEach((m,i)=>{m.position.x=u.frontHome[i]-0.38*impact;m.rotation.z=impact*0.12*(i%2?1:-1);});});
          skidMarks.forEach((m,i)=>{m.material.opacity=Math.min(0.55,approach*0.7)*(elapsed<4.5?1:Math.max(0,1-(elapsed-4.5)/3));m.position.x=-13+13*approach-5.5-(i?0.4:0);});
          accidentDebris.forEach((piece,index)=>{
            const d=piece.userData,progress=Math.max(0,Math.min(1,(elapsed-1.65-(index%4)*0.045)/1.2));
            piece.visible=elapsed>1.65;
            const distance=d.speed*progress;
            piece.position.set(Math.cos(d.angle)*distance,Math.sin(d.angle)*distance,0.35+Math.sin(progress*Math.PI)*d.speed*0.22);
            piece.rotation.set(progress*d.spin,progress*d.spin*0.7,progress*d.spin);
          });
          accidentDust.forEach((puff,index)=>{
            const d=puff.userData,age=Math.max(0,elapsed-1.65),cycle=Math.min(1,age/2.8);
            puff.position.set(d.side+Math.sin(elapsed*1.7+index)*1.4,Math.cos(elapsed+index)*1.6,1+cycle*(7+(index%4)*1.8));
            const size=0.7+cycle*2.8;puff.scale.set(size,size,size);
            puff.material.opacity=elapsed>1.65?0.25*(1-cycle):0;
          });
          map.triggerRepaint();
        }
        if(collapseRunning){
          const elapsed=(performance.now()-collapseStartAt)/1000;
          const buildingFade=Math.max(0,1-elapsed/1.8);
          concreteMat.opacity=buildingFade;structureGroup.visible=buildingFade>0.01;
          collapseDebris.forEach((chunk)=>{
            const d=chunk.userData,localTime=elapsed-d.delay;
            if(localTime<0){chunk.visible=false;return;}
            chunk.visible=true;
            const t=Math.min(1,localTime/d.duration),ease=t*t*(3-2*t);
            chunk.position.set(d.startX+(d.endX-d.startX)*ease,d.startY+(d.endY-d.startY)*ease,d.startZ*(1-ease)+0.65*ease+Math.sin(t*Math.PI)*3.2);
            chunk.rotation.set(d.spin*localTime,d.spin*0.7*localTime,d.rot+localTime*d.spin);
          });
          collapseDust.forEach((puff,index)=>{
            const d=puff.userData,cycle=(elapsed*0.22+d.phase)%1;
            puff.position.set(d.side*2.8+Math.sin(elapsed+index)*7,Math.cos(elapsed*0.7+index)*7,5+cycle*95);
            const size=1.2+cycle*4.2;puff.scale.set(size,size,size);
            puff.material.opacity=0.22*(1-cycle);
          });
          map.triggerRepaint();
        }
        if(running){
          const now=performance.now();if(!startAt)startAt=now;
          rescueLabelBoxes=[];
          const elapsed=(now-startAt)/1000;waterUniforms.uTime.value=elapsed;rise=Math.min(1.6,elapsed*.04);waterUniforms.uRise.value=rise*scale;if(now-lastWidthUpdate>520){updateWaterWidth(Math.min(125,55+elapsed*1.8));lastWidthUpdate=now;}
          boats.forEach((boat,index)=>{const cycle=(elapsed*.018+boat.userData.phase)%2;const progress=(cycle<=1?1-cycle:cycle-1)*(river.length-1),i=Math.min(Math.floor(progress),river.length-2),f=progress-i,a=river[i],b=river[i+1],lng=a[0]+(b[0]-a[0])*f,lat=a[1]+(b[1]-a[1])*f,p=toMercator(lng,lat,terrainHeight(lng,lat,32)+rise);boat.position.set(p.x,p.y,p.z);boat.scale.set(scale*12,-scale*12,scale*12);const heading=-Math.atan2(b[1]-a[1],(b[0]-a[0])*cosLat);boat.rotation.z=heading+(cycle<=1?Math.PI:0);if(index===0)placeRescueTag(boatTags[0],lng,lat);if(index===1)placeRescueTag(boatTags[1],lng,lat);});
          helicopters.forEach((h,index)=>{const center=river[Math.floor(river.length/2)],angle=elapsed*.22+(index*Math.PI),radiusLng=.0025,radiusLat=.00155;const lng=center[0]+Math.cos(angle)*radiusLng,lat=center[1]+Math.sin(angle)*radiusLat,p=toMercator(lng,lat,terrainHeight(lng,lat,95+index*12)+Math.sin(elapsed*1.5+index)*5);h.group.position.set(p.x,p.y,p.z);h.group.scale.set(scale*9,-scale*9,scale*9);h.group.rotation.z=-angle+(index===0?Math.PI/2:-Math.PI/2);h.rotor.rotation.z=elapsed*15;h.tailRotor.rotation.x=elapsed*18;placeRescueTag(heliTags[index],lng,lat);});
          trucks.forEach((truck,index)=>{const cycle=(elapsed*.035+truck.userData.phase)%2;const progress=index===0?(cycle<=1?cycle:2-cycle):(cycle<=1?1-cycle:cycle-1);const t=progress*(river.length-1),i=Math.min(Math.floor(t),river.length-2),f=t-i,a=river[i],b=river[i+1],lng=a[0]+(b[0]-a[0])*f,riverLat=a[1]+(b[1]-a[1])*f;const lat=riverLat+(index===0?0.00215:-0.00215),p=toMercator(lng,lat,terrainHeight(lng,lat,32));truck.position.set(p.x,p.y,p.z);truck.scale.set(scale*10,-scale*10,scale*10);const heading=-Math.atan2(b[1]-a[1],(b[0]-a[0])*cosLat);truck.rotation.z=heading+(progress<0.5?0:Math.PI);placeRescueTag(truckTags[index],lng,lat);});
          map.triggerRepaint();
        }
        camera.projectionMatrix.fromArray(matrix);camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
        renderer.resetState();renderer.render(scene,camera);
      },
      startLandslide(){window.RescueAudio&&RescueAudio.play('landslide');landslideRunning=true;landslideStartAt=performance.now();landslideGroup.visible=true;landslideDust.visible=true;map.triggerRepaint();},
      showResponseFleet(name){Object.values(responseFleetGroups).forEach(group=>group.visible=false);if(responseFleetGroups[name]){responseFleetGroups[name].visible=true;responseFleetGroups[name].userData.startedAt=performance.now();}map.triggerRepaint();},
      hideResponseFleets(){Object.values(responseFleetGroups).forEach(group=>group.visible=false);map.triggerRepaint();},
      stopLandslide(){landslideRunning=false;landslideGroup.visible=false;landslideDust.visible=false;map.triggerRepaint();},
      startFire(){window.RescueAudio&&RescueAudio.play('fire');fireRunning=true;fireStartAt=performance.now();fireGroup.visible=true;map.triggerRepaint();},
      stopFire(){fireRunning=false;fireGroup.visible=false;map.triggerRepaint();},
      startCollapse(){window.RescueAudio&&RescueAudio.play('collapse');collapseRunning=true;collapseStartAt=performance.now();collapseGroup.visible=true;structureGroup.visible=true;concreteMat.opacity=1;collapseDebris.forEach(chunk=>chunk.visible=false);map.triggerRepaint();},
      stopCollapse(){collapseRunning=false;collapseGroup.visible=false;structureGroup.visible=true;concreteMat.opacity=1;map.triggerRepaint();},
      startAccident(){window.RescueAudio&&RescueAudio.play('accident');accidentRunning=true;accidentStartAt=performance.now();accidentGroup.visible=true;accidentCarA.position.set(-13,0,0);accidentCarB.position.set(13,0,0);accidentCarA.rotation.set(0,0,0);accidentCarB.rotation.set(0,0,Math.PI);accidentDebris.forEach(piece=>piece.visible=false);accidentDust.forEach(puff=>puff.material.opacity=0);map.triggerRepaint();},
      stopAccident(){accidentRunning=false;accidentGroup.visible=false;accidentDebris.forEach(piece=>piece.visible=false);skidMarks.forEach(m=>m.material.opacity=0);accidentCarA.userData.body.scale.x=1;accidentCarB.userData.body.scale.x=1;[accidentCarA,accidentCarB].forEach(c=>c.userData.front.forEach((m,i)=>{m.position.x=c.userData.frontHome[i];m.rotation.z=0;}));map.triggerRepaint();},
      startSecurity(){window.RescueAudio&&RescueAudio.play('security');securityRunning=true;securityStartAt=performance.now();securityGroup.visible=true;map.triggerRepaint();},
      stopSecurity(){securityRunning=false;securityGroup.visible=false;map.triggerRepaint();},
      refreshTerrain(){updateWaterWidth(currentWaterWidth);map.triggerRepaint();},
      start(){running=true;startAt=0;water.visible=true;
      // Restore only the response assets explicitly enabled in the flood controls.
      boats.forEach(asset=>asset.visible=!!($('asset-boats')&&$('asset-boats').checked));
      helicopters.forEach(asset=>asset.group.visible=!!($('asset-helicopter')&&$('asset-helicopter').checked));
      trucks.forEach(asset=>asset.visible=!!($('asset-truck')&&$('asset-truck').checked));
      bridges.forEach(bridge=>bridge.visible=$('layer-road-bridge').checked);
      allRescueTags.forEach(tag=>tag.getElement().style.display='flex');
      const reveal=(id,control)=>{if(map.getLayer(id))map.setLayoutProperty(id,'visibility',$(control)&&$(control).checked?'visible':'none');};
      reveal('training-impact-zones','layer-impact-zones');reveal('training-impact-outline','layer-impact-zones');
      reveal('training-building-points','layer-buildings');reveal('training-building-labels','layer-buildings');
      reveal('training-rescue-points','layer-rescue-units');reveal('training-rescue-labels','layer-rescue-units');
      reveal('training-shelter-points','layer-rescue-units');reveal('training-shelter-labels','layer-rescue-units');
      reveal('training-medical-points','layer-rescue-units');reveal('training-medical-labels','layer-rescue-units');
      reveal('training-evacuation-route','layer-impact-zones');
      reveal('training-road-lines','layer-road-bridge');reveal('training-bridge-lines','layer-road-bridge');reveal('training-bridge-points','layer-road-bridge');reveal('training-bridge-labels','layer-road-bridge');
      if(map.getLayer('osm-impacted-buildings-3d'))map.setLayoutProperty('osm-impacted-buildings-3d','visibility',$('layer-affected-buildings').checked?'visible':'none');
      map.triggerRepaint();},
      setBridgeVisibility(visible){bridges.forEach(bridge=>bridge.visible=visible&&running);map.triggerRepaint();},
      setAssetVisibility(name,visible){
        if(name==='boats')boats.forEach(asset=>asset.visible=visible);
        if(name==='helicopter')helicopters.forEach(asset=>asset.group.visible=visible);
        if(name==='truck')trucks.forEach(asset=>asset.visible=visible);
        map.triggerRepaint();
      },
      stop(){
        running=false;rise=0;water.visible=false;
        bridges.forEach(bridge=>bridge.visible=false);
        boats.forEach(asset=>asset.visible=false);
        helicopters.forEach(asset=>asset.group.visible=false);
        trucks.forEach(asset=>asset.visible=false);
        Object.values(responseFleetGroups).forEach(group=>group.visible=false);
        waterUniforms.uRise.value=0;waterUniforms.uTime.value=0;
        allRescueTags.forEach(tag=>tag.getElement().style.display='none');
        map.triggerRepaint();
      }
    };
    map.addLayer(layer);threeDDisaster=layer;return layer;
  };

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
  map.on('load',()=>{
    // Scenario footprints are explicitly illustrative training geometry around Mingora.
    const scenarioTrainingData={type:'FeatureCollection',features:[
      {type:'Feature',properties:{scenario:'landslide',label:'SIMULATED SLOPE FAILURE'},geometry:{type:'Polygon',coordinates:[[[72.342,34.805],[72.348,34.804],[72.354,34.797],[72.350,34.795],[72.346,34.799],[72.342,34.805]]]}},
      {type:'Feature',properties:{scenario:'landslide',label:'DEBRIS RUNOUT ZONE'},geometry:{type:'Polygon',coordinates:[[[72.349,34.798],[72.357,34.797],[72.363,34.791],[72.358,34.789],[72.352,34.793],[72.349,34.798]]]}},
      {type:'Feature',properties:{scenario:'earthquake',label:'SIMULATED IMPACT ZONE'},geometry:{type:'Polygon',coordinates:[[[72.337,34.791],[72.349,34.789],[72.354,34.800],[72.343,34.804],[72.337,34.791]]]}},
      {type:'Feature',properties:{scenario:'earthquake',label:'SIMULATED IMPACT ZONE'},geometry:{type:'Polygon',coordinates:[[[72.365,34.790],[72.378,34.792],[72.381,34.802],[72.368,34.804],[72.365,34.790]]]}},
      {type:'Feature',properties:{scenario:'fire',label:'ILLUSTRATIVE FIRE PERIMETER'},geometry:{type:'Polygon',coordinates:[[[72.350,34.800],[72.355,34.798],[72.360,34.801],[72.359,34.806],[72.353,34.807],[72.350,34.800]]]}},
      {type:'Feature',properties:{scenario:'collapse',label:'SIMULATED COLLAPSE SITE'},geometry:{type:'Polygon',coordinates:[[[72.369,34.796],[72.372,34.796],[72.372,34.799],[72.369,34.799],[72.369,34.796]]]}},
      {type:'Feature',properties:{scenario:'accident',label:'SIMULATED ROAD INCIDENT'},geometry:{type:'Polygon',coordinates:[[[72.35988,34.77148],[72.36052,34.77148],[72.36052,34.77192],[72.35988,34.77192],[72.35988,34.77148]]]}},
      {type:'Feature',properties:{scenario:'security',label:'SIMULATED SECURITY EXERCISE ZONE'},geometry:{type:'Polygon',coordinates:[[[72.3541,34.7742],[72.3562,34.7742],[72.3562,34.7758],[72.3541,34.7758],[72.3541,34.7742]]]}}
    ]};
    map.addSource('scenario-training-effects',{type:'geojson',data:scenarioTrainingData});
    map.addLayer({id:'scenario-training-fill',type:'fill',source:'scenario-training-effects',
      paint:{'fill-color':['match',['get','scenario'],'landslide','#c084fc','earthquake','#f59e0b','fire','#ef4444','collapse','#94a3b8','accident','#fb923c','security','#38bdf8','#64748b'],'fill-opacity':['match',['get','scenario'],'landslide',0.17,0.30]}});
    map.addLayer({id:'scenario-training-outline',type:'line',source:'scenario-training-effects',
      paint:{'line-color':['match',['get','scenario'],'landslide','#d8b4fe','earthquake','#fcd34d','fire','#fca5a5','collapse','#e2e8f0','accident','#fdba74','security','#7dd3fc','#cbd5e1'],'line-width':2,'line-dasharray':[2,1]}});
    map.addLayer({id:'scenario-training-labels',type:'symbol',source:'scenario-training-effects',
      layout:{'text-field':['get','label'],'text-size':10,'text-anchor':'center','text-allow-overlap':false},
      paint:{'text-color':'#ffffff','text-halo-color':'#111827','text-halo-width':1.5}});
    ['scenario-training-fill','scenario-training-outline','scenario-training-labels'].forEach(id=>map.setLayoutProperty(id,'visibility','none'));
    // Earthquake training effect: pulsing epicentre markers and expanding shockwave rings.
    map.addSource('earthquake-training-centres',{type:'geojson',data:{type:'FeatureCollection',features:[
      {type:'Feature',properties:{name:'TRAINING EPICENTRE A'},geometry:{type:'Point',coordinates:[72.3455,34.7970]}},
      {type:'Feature',properties:{name:'TRAINING EPICENTRE B'},geometry:{type:'Point',coordinates:[72.3725,34.7960]}}
    ]}});
    map.addLayer({id:'earthquake-shockwave-ring',type:'circle',source:'earthquake-training-centres',layout:{visibility:'none'},
      paint:{'circle-radius':18,'circle-color':'#fbbf24','circle-opacity':0.04,'circle-stroke-color':'#fde68a','circle-stroke-width':3,'circle-stroke-opacity':0.85}});
    map.addLayer({id:'earthquake-epicentre-core',type:'circle',source:'earthquake-training-centres',layout:{visibility:'none'},
      paint:{'circle-radius':7,'circle-color':'#f97316','circle-opacity':0.95,'circle-stroke-color':'#fff7ed','circle-stroke-width':2}});
    map.addLayer({id:'earthquake-epicentre-labels',type:'symbol',source:'earthquake-training-centres',layout:{visibility:'none','text-field':['get','name'],'text-size':10,'text-offset':[0,1.8],'text-anchor':'top'},
      paint:{'text-color':'#fff7ed','text-halo-color':'#451a03','text-halo-width':1.5}});
    const setEarthquakeLayers=visible=>{
      ['earthquake-shockwave-ring','earthquake-epicentre-core','earthquake-epicentre-labels'].forEach(id=>map.setLayoutProperty(id,'visibility',visible?'visible':'none'));
    };
    startEarthquakeEffect=()=>{
      earthquakeRunning=true;earthquakeStartAt=performance.now();window.RescueAudio&&RescueAudio.play('earthquake');
      earthquakeBaseBearing=map.getBearing();earthquakeBasePitch=map.getPitch();
      setEarthquakeLayers(true);map.triggerRepaint();
    };
    stopEarthquakeEffect=()=>{
      earthquakeRunning=false;setEarthquakeLayers(false);
      if(earthquakeBaseBearing!==null&&earthquakeBasePitch!==null){
        map.jumpTo({bearing:earthquakeBaseBearing,pitch:earthquakeBasePitch});
      }
      earthquakeBaseBearing=null;earthquakeBasePitch=null;
      map.setPaintProperty('earthquake-shockwave-ring','circle-radius',18);
      map.setPaintProperty('earthquake-shockwave-ring','circle-stroke-opacity',0.85);
      map.triggerRepaint();
    };
    map.on('render',()=>{
      if(!earthquakeRunning)return;
      const t=(performance.now()-earthquakeStartAt)/1000;
      const pulse=(t*0.72)%1;
      map.setPaintProperty('earthquake-shockwave-ring','circle-radius',12+pulse*52);
      map.setPaintProperty('earthquake-shockwave-ring','circle-stroke-opacity',0.95-pulse*0.78);
      map.setPaintProperty('earthquake-epicentre-core','circle-radius',7+Math.sin(t*8)*2.2);
      // Subtle camera tremor: restrained bearing and pitch oscillation, restored on stop.
      if(earthquakeBaseBearing!==null&&earthquakeBasePitch!==null){
        map.setBearing(earthquakeBaseBearing+Math.sin(t*27)*0.42+Math.sin(t*41)*0.16);
        map.setPitch(earthquakeBasePitch+Math.sin(t*31)*0.24);
      }
      map.triggerRepaint();
    });
    map.addSource('swat-training-flood',{type:'geojson',data:buildTrainingFloodData(0.0025)});
    map.addLayer({id:'training-flood-extent',type:'fill',source:'swat-training-flood',filter:['==',['get','kind'],'illustrative-extent'],layout:{visibility:'none'},paint:{'fill-color':'#168eea','fill-opacity':0.28}});
    map.addLayer({id:'training-flood-edge',type:'line',source:'swat-training-flood',filter:['==',['get','kind'],'illustrative-extent'],layout:{visibility:'none'},paint:{'line-color':'#65c8ff','line-width':2,'line-opacity':0.9}});
    map.addLayer({id:'training-flood-flow',type:'line',source:'swat-training-flood',filter:['==',['get','kind'],'river-channel-demo'],layout:{visibility:'none','line-cap':'round','line-join':'round'},paint:{'line-color':'#32b8ff','line-width':9,'line-opacity':0.8,'line-blur':2}});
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
        {type:'Feature',properties:{kind:'rescue',label:'SIM RESCUE UNIT 02'},geometry:{type:'Point',coordinates:[72.382,34.8000]}},
        {type:'Feature',properties:{kind:'shelter',label:'SAFE SHELTER A'},geometry:{type:'Point',coordinates:[72.358,34.8030]}},
        {type:'Feature',properties:{kind:'shelter',label:'SAFE SHELTER B'},geometry:{type:'Point',coordinates:[72.389,34.8005]}},
        {type:'Feature',properties:{kind:'medical',label:'MEDICAL AID A'},geometry:{type:'Point',coordinates:[72.348,34.8018]}},
        {type:'Feature',properties:{kind:'medical',label:'MEDICAL AID B'},geometry:{type:'Point',coordinates:[72.398,34.7990]}},
        {type:'Feature',properties:{kind:'road',label:'SIMULATED RIVER ROAD · NORTH BANK'},geometry:{type:'LineString',coordinates:[[72.326,34.8025],[72.341,34.8022],[72.356,34.8017],[72.372,34.8014],[72.388,34.8018],[72.404,34.8024]]}},
        {type:'Feature',properties:{kind:'road',label:'SIMULATED RIVER ROAD · SOUTH BANK'},geometry:{type:'LineString',coordinates:[[72.326,34.7885],[72.342,34.7889],[72.358,34.7882],[72.374,34.7879],[72.390,34.7887],[72.404,34.7892]]}},
        {type:'Feature',properties:{kind:'bridge',label:'BRIDGE A · TRAINING'},geometry:{type:'LineString',coordinates:[[72.3578,34.7882],[72.3590,34.7940],[72.3602,34.8016]]}},
        {type:'Feature',properties:{kind:'bridge',label:'BRIDGE B · TRAINING'},geometry:{type:'LineString',coordinates:[[72.3855,34.7884],[72.3867,34.7932],[72.3879,34.8017]]}},

        {type:'Feature',properties:{kind:'evacuation',label:'EVACUATION ROUTE'},geometry:{type:'LineString',coordinates:[[72.333,34.803],[72.346,34.802],[72.358,34.803],[72.372,34.802],[72.389,34.8005],[72.402,34.800]]}}
      ]
    };
    trainingImpactPolygons=trainingAssets.features
      .filter(feature=>feature.properties.kind==='impact-zone')
      .map(feature=>feature.geometry.coordinates[0]);
    map.addSource('swat-training-assets',{type:'geojson',data:trainingAssets});
    map.addSource('osm-impacted-buildings',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
    map.addSource('osm-outside-training-buildings',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
    const emptyOperations={type:'FeatureCollection',features:[]};
    map.addSource('live-incidents',{type:'geojson',data:emptyOperations});
    map.addSource('live-response-teams',{type:'geojson',data:emptyOperations});
    map.addLayer({id:'live-incident-points',type:'circle',source:'live-incidents',layout:{visibility:'none'},
      paint:{'circle-radius':['interpolate',['linear'],['zoom'],8,6,15,11],'circle-color':['match',['get','severity'],'Critical','#ef4444','High','#f97316','Medium','#eab308','#38bdf8'],'circle-stroke-color':'#ffffff','circle-stroke-width':2}});
    map.addLayer({id:'live-incident-labels',type:'symbol',source:'live-incidents',layout:{visibility:'none','text-field':['concat','#',['to-string',['get','id']],' · ',['get','title']],'text-size':11,'text-offset':[0,1.5],'text-anchor':'top','text-optional':true},paint:{'text-color':'#fff1f2','text-halo-color':'#17212b','text-halo-width':1.5}});
    map.addLayer({id:'live-team-points',type:'circle',source:'live-response-teams',layout:{visibility:'none'},
      paint:{'circle-radius':['interpolate',['linear'],['zoom'],8,6,15,10],'circle-color':['match',['get','status'],'Available','#22c55e','Busy','#f59e0b','Deployed','#38bdf8','#94a3b8'],'circle-stroke-color':'#ecfeff','circle-stroke-width':2}});
    map.addLayer({id:'live-team-labels',type:'symbol',source:'live-response-teams',layout:{visibility:'none','text-field':['get','team_name'],'text-size':11,'text-offset':[0,1.5],'text-anchor':'top','text-optional':true},paint:{'text-color':'#d1fae5','text-halo-color':'#10231b','text-halo-width':1.5}});
    const toPointFeatures=(rows,kind)=>rows.filter(row=>Number.isFinite(Number(row.latitude))&&Number.isFinite(Number(row.longitude)))
      .map(row=>({type:'Feature',properties:{...row,kind},geometry:{type:'Point',coordinates:[Number(row.longitude),Number(row.latitude)]}}));
    refreshLiveOperations=async()=>{
      try{
        const response=await fetch('/api/simulation-operations',{credentials:'same-origin',cache:'no-store'});
        if(!response.ok)throw new Error('HTTP '+response.status);
        const data=await response.json();
        const incidents=Array.isArray(data.incidents)?data.incidents:[];
        const teams=Array.isArray(data.teams)?data.teams:[];
        liveIncidents=incidents;
        liveTeams=teams;
        const incidentSelect=$('dispatch-incident-select');
        const currentSelection=incidentSelect.value;
        incidentSelect.innerHTML='';
        const placeholder=document.createElement('option');
        placeholder.value='';
        placeholder.textContent=incidents.length?'Choose an incident…':'No mapped open incidents';
        incidentSelect.appendChild(placeholder);
        incidents.forEach(incident=>{
          const option=document.createElement('option');
          option.value=String(incident.id);
          option.textContent='#'+incident.id+' · '+(incident.title||incident.category||'Incident')+' · '+(incident.severity||'Unknown');
          incidentSelect.appendChild(option);
        });
        if(currentSelection&&incidents.some(item=>String(item.id)===currentSelection)){
          incidentSelect.value=currentSelection;
        }else if(selectedDispatchIncident){
          selectedDispatchIncident=null;
          $('dispatch-analysis-result').textContent='Selected incident is no longer open or no longer has mapped coordinates.';
          $('dispatch-team-recommendation').hidden=true;
          $('dispatch-review-link').hidden=true;
        }
        $('dispatch-analyze-btn').disabled=!incidentSelect.value;

        map.getSource('live-incidents').setData({type:'FeatureCollection',features:toPointFeatures(incidents,'incident')});
        map.getSource('live-response-teams').setData({type:'FeatureCollection',features:toPointFeatures(teams,'team')});
        $('status-live-incidents').textContent=incidents.length+' mapped';
        $('status-live-teams').textContent=teams.length+' registered';
        $('status-live-incidents').classList.toggle('muted',incidents.length===0);
        $('status-live-teams').classList.toggle('muted',teams.length===0);
      }catch(error){
        $('status-live-incidents').textContent='Unavailable';
        $('status-live-teams').textContent='Unavailable';
        console.warn('Live operations layer unavailable:',error);
      }
    };
    const chooseDispatchIncident=id=>{
      selectedDispatchIncident=liveIncidents.find(item=>String(item.id)===String(id))||null;
      $('dispatch-analyze-btn').disabled=!selectedDispatchIncident;
      $('dispatch-team-recommendation').hidden=true;
      $('dispatch-review-link').hidden=true;
      $('dispatch-analysis-result').textContent=selectedDispatchIncident
        ? 'Selected: #'+selectedDispatchIncident.id+' · '+(selectedDispatchIncident.title||'Untitled')+' · '+(selectedDispatchIncident.severity||'Unknown')+' severity.'
        : 'No incident selected.';
      const currentAssignment=selectedDispatchIncident?.assigned_to;
      $('dispatch-analysis-status').textContent=selectedDispatchIncident
        ? (currentAssignment && currentAssignment!=='Nobody'
          ? 'Already assigned to '+currentAssignment+'. AI review will not replace this assignment.'
          : 'Ready for AI review. No team is currently assigned.')
        : 'Select an incident with saved GPS coordinates.';
      if(selectedDispatchIncident)$('dispatch-incident-select').value=String(selectedDispatchIncident.id);
    };
    $('dispatch-incident-select').addEventListener('change',event=>chooseDispatchIncident(event.target.value));
    const distanceKm=(a,b)=>{
      const rad=value=>value*Math.PI/180;
      const dLat=rad(b.latitude-a.latitude),dLon=rad(b.longitude-a.longitude);
      const lat1=rad(a.latitude),lat2=rad(b.latitude);
      const h=Math.sin(dLat/2)**2+Math.cos(lat1)*Math.cos(lat2)*Math.sin(dLon/2)**2;
      return 6371*2*Math.asin(Math.sqrt(h));
    };
    const eligibleTeamTypes={
      'Fire':['Fire Brigade'],
      'Medical':['Ambulance','Medical Unit'],
      'Road Accident':['Ambulance','Medical Unit'],
      'Security':['Police'],
      'Flood':['Fire Brigade'],
      'Other':['Ambulance','Medical Unit','Fire Brigade','Police']
    };
    $('dispatch-analyze-btn').addEventListener('click',async()=>{
      const incident=selectedDispatchIncident;
      if(!incident)return;
      const button=$('dispatch-analyze-btn');
      button.disabled=true;
      button.textContent='Analyzing…';
      $('dispatch-analysis-status').textContent='Checking incident context and available response teams…';
      $('dispatch-analysis-result').textContent='Gemini analysis in progress. This does not dispatch a team.';
      $('dispatch-team-recommendation').hidden=true;
      $('dispatch-review-link').hidden=true;
      const allowed=eligibleTeamTypes[incident.category]||eligibleTeamTypes.Other;
      const candidates=liveTeams.filter(team=>team.status==='Available'&&allowed.includes(team.team_type)
        &&Number.isFinite(Number(team.latitude))&&Number.isFinite(Number(team.longitude)))
        .map(team=>({...team,distance_km:distanceKm(incident,team)}))
        .sort((a,b)=>a.distance_km-b.distance_km);
      const nearest=candidates[0]||null;
      const context=[
        'Analyze this real RescueIQ incident for an administrator. Give a concise assessment and dispatch suitability recommendation. Write in plain text only: no Markdown headings, asterisks, hash symbols, tables, or bullet formatting. Use short labeled paragraphs.',
        'Incident ID: '+incident.id,
        'Title: '+(incident.title||'Not supplied'),
        'Description: '+(incident.description||'Not supplied'),
        'Category stored by RescueIQ: '+(incident.category||'Unknown'),
        'Severity stored by RescueIQ: '+(incident.severity||'Unknown'),
        'Priority score: '+(incident.priority??'Unknown'),
        'Location: '+(incident.location||'Unknown'),
        'Current status: '+(incident.status||'Unknown'),
        'Already assigned to: '+(incident.assigned_to||'Nobody'),
        'Available compatible teams (database records): '+JSON.stringify(candidates.map(team=>({name:team.team_name,type:team.team_type,status:team.status,distance_km:Number(team.distance_km.toFixed(2))}))),
        'IMPORTANT RESOURCE RULES: If Already assigned to is not Nobody, clearly state that the incident is already assigned to that exact team. Do not describe it as unassigned. Do not recommend replacing, reassigning or dispatching another team unless an administrator explicitly requests reassignment. If the compatible available teams list is empty, state that no additional compatible team is currently available; this does not cancel or invalidate an existing assignment. Keep existing assignment status and resource availability as two separate facts.',
        'Do not invent road conditions, ETA, GPS precision, weather or emergency service availability. Treat coordinates as registered team locations, not verified live GPS. Do not dispatch; human approval is mandatory.'
      ].join('\n');
      try{
        // Fetch a fresh token immediately before the POST. This avoids stale
        // page-rendered tokens after long-lived tabs or session refreshes.
        const tokenResponse=await fetch('/api/csrf-token',{
          method:'GET',credentials:'same-origin',cache:'no-store',
          headers:{'Accept':'application/json'}
        });
        const tokenPayload=await tokenResponse.json().catch(()=>({}));
        if(!tokenResponse.ok||!tokenPayload.csrf_token){
          throw new Error(tokenPayload.message||'Could not refresh the security token. Reload and sign in again.');
        }
        const requestHeaders={
          'Content-Type':'application/json',
          'Accept':'application/json',
          'X-CSRFToken':tokenPayload.csrf_token
        };
        const response=await fetch('/api/ai/assist',{
          method:'POST',
          credentials:'same-origin',
          cache:'no-store',
          headers:requestHeaders,
          body:JSON.stringify({feature:'dispatch',context})
        });
        const responseText=await response.text();
        let result;
        try{result=JSON.parse(responseText);}catch(parseError){
          const detail=responseText.replace(/<[^>]*>/g,' ').replace(/\\s+/g,' ').trim().slice(0,240);
          throw new Error('Server returned a non-JSON response (HTTP '+response.status+'). '+(detail||'Check Flask terminal logs.'));
        }
        if(!response.ok||!result.success)throw new Error(result.message||'Gemini analysis unavailable.');
        $('dispatch-analysis-result').textContent=result.answer;
        $('dispatch-analysis-status').textContent='Gemini advisory generated. Administrator verification required.';
      }catch(error){
        $('dispatch-analysis-result').textContent=error.message+' You can still review the incident using the existing admin workflow.';
        $('dispatch-analysis-status').textContent='AI analysis unavailable; no dispatch action was taken.';
      }
      if(nearest){
        const eta=Math.max(1,Math.ceil((nearest.distance_km*1.3/(nearest.team_type==='Ambulance'?35:nearest.team_type==='Police'?40:30))*60));
        $('dispatch-team-recommendation').textContent='Nearest compatible available team: '+nearest.team_name+' ('+nearest.team_type+') · '+nearest.distance_km.toFixed(1)+' km straight-line distance · rough planning estimate '+eta+' min. This is not a verified road ETA.';
        $('dispatch-team-recommendation').hidden=false;
      }else{
        const hasExistingAssignment=incident.assigned_to && incident.assigned_to!=='Nobody';
        $('dispatch-team-recommendation').textContent=hasExistingAssignment
          ? 'No additional compatible team is currently marked Available in the database. Existing assignment to '+incident.assigned_to+' remains unchanged.'
          : 'No compatible team is currently marked Available in the database. Review fleet status before assigning.';
        $('dispatch-team-recommendation').hidden=false;
      }
      $('dispatch-review-link').href='/incident/'+incident.id;
      $('dispatch-review-link').hidden=false;
      button.disabled=false;
      button.textContent='Analyze with Gemini';
    });
    const openOperationsPopup=(event,kind)=>{
      const feature=event.features&&event.features[0];if(!feature)return;
      const p=feature.properties||{};
      const lines=kind==='incident'
        ? ['INCIDENT #'+p.id,p.title||'Untitled incident','Severity: '+(p.severity||'Unknown'),'Status: '+(p.status||'Unknown'),'Location: '+(p.location||'Not specified'),'Assigned: '+(p.assigned_to||'Unassigned')]
        : [p.team_name||'Response team','Type: '+(p.team_type||'Unknown'),'Status: '+(p.status||'Unknown')];
      new maplibregl.Popup({offset:12,closeButton:true})
        .setLngLat(feature.geometry.coordinates)
        .setText(lines.join(' · '))
        .addTo(map);
    };
    map.on('click','live-incident-points',event=>{
      const feature=event.features&&event.features[0];
      if(feature)chooseDispatchIncident(feature.properties.id);
      openOperationsPopup(event,'incident');
    });
    map.on('click','live-team-points',event=>openOperationsPopup(event,'team'));
    map.on('mouseenter','live-incident-points',()=>map.getCanvas().style.cursor='pointer');
    map.on('mouseleave','live-incident-points',()=>map.getCanvas().style.cursor='');
    map.on('mouseenter','live-team-points',()=>map.getCanvas().style.cursor='pointer');
    map.on('mouseleave','live-team-points',()=>map.getCanvas().style.cursor='');
    map.addLayer({id:'osm-impacted-buildings-3d',type:'fill-extrusion',source:'osm-impacted-buildings',minzoom:12.5,
      paint:{
        'fill-extrusion-color':'#ef6548',
        'fill-extrusion-height':['coalesce',['get','height'],['*',['coalesce',['get','levels'],2],3.2]],
        'fill-extrusion-base':0,'fill-extrusion-opacity':1,'fill-extrusion-vertical-gradient':true
      }});
    map.setLayoutProperty('osm-impacted-buildings-3d','visibility','none');
    map.addLayer({id:'training-impact-zones',type:'fill',source:'swat-training-assets',filter:['==',['get','kind'],'impact-zone'],paint:{'fill-color':'#f59e0b','fill-opacity':0.23}});
    map.addLayer({id:'training-impact-outline',type:'line',source:'swat-training-assets',filter:['==',['get','kind'],'impact-zone'],paint:{'line-color':'#fbbf24','line-width':2,'line-dasharray':[2,1]}});
    map.addLayer({id:'training-road-lines',type:'line',source:'swat-training-assets',filter:['==',['get','kind'],'road'],layout:{visibility:'none','line-cap':'round','line-join':'round'},paint:{'line-color':'#f6d365','line-width':3,'line-opacity':0.9,'line-dasharray':[2,1]}});
    map.addLayer({id:'training-bridge-lines',type:'line',source:'swat-training-assets',filter:['==',['get','kind'],'bridge'],layout:{visibility:'none','line-cap':'round'},paint:{'line-color':'#ff654f','line-width':7,'line-opacity':0.95}});
    map.addLayer({id:'training-bridge-points',type:'circle',source:'swat-training-assets',filter:['==',['get','kind'],'bridge'],layout:{visibility:'none'},paint:{'circle-radius':7,'circle-color':'#ff654f','circle-stroke-color':'#fff1ed','circle-stroke-width':2}});
    map.addLayer({id:'training-bridge-labels',type:'symbol',source:'swat-training-assets',filter:['==',['get','kind'],'bridge'],layout:{visibility:'none','symbol-placement':'line-center','text-field':['get','label'],'text-size':10,'text-offset':[0,-1.2]},paint:{'text-color':'#ffe2dc','text-halo-color':'#301b1a','text-halo-width':1.5}});
    map.addLayer({id:'training-building-points',type:'circle',source:'swat-training-assets',filter:['==',['get','kind'],'building'],paint:{'circle-radius':6,'circle-color':'#fb923c','circle-stroke-color':'#fff7ed','circle-stroke-width':1.5}});
    map.addLayer({id:'training-building-labels',type:'symbol',source:'swat-training-assets',filter:['==',['get','kind'],'building'],layout:{'text-field':['get','label'],'text-size':10,'text-offset':[0,1.2],'text-anchor':'top','text-allow-overlap':false,'text-ignore-placement':false},paint:{'text-color':'#fff7ed','text-halo-color':'#17212b','text-halo-width':1.2}});
    map.addLayer({id:'training-rescue-points',type:'circle',source:'swat-training-assets',filter:['==',['get','kind'],'rescue'],paint:{'circle-radius':8,'circle-color':'#22c55e','circle-stroke-color':'#ecfdf5','circle-stroke-width':2}});
    map.addLayer({id:'training-rescue-labels',type:'symbol',source:'swat-training-assets',filter:['==',['get','kind'],'rescue'],layout:{'text-field':['get','label'],'text-size':10,'text-offset':[0,1.4],'text-anchor':'top','text-allow-overlap':false,'text-ignore-placement':false},paint:{'text-color':'#bbf7d0','text-halo-color':'#10231b','text-halo-width':1.3}});
    map.addLayer({id:'training-shelter-points',type:'circle',source:'swat-training-assets',filter:['==',['get','kind'],'shelter'],paint:{'circle-radius':10,'circle-color':'#16a34a','circle-stroke-color':'#dcfce7','circle-stroke-width':2}});
    map.addLayer({id:'training-shelter-labels',type:'symbol',source:'swat-training-assets',filter:['==',['get','kind'],'shelter'],layout:{'text-field':['get','label'],'text-size':11,'text-offset':[0,1.5],'text-anchor':'top','text-allow-overlap':false,'text-ignore-placement':false},paint:{'text-color':'#dcfce7','text-halo-color':'#052e16','text-halo-width':1.5}});
    map.addLayer({id:'training-medical-points',type:'circle',source:'swat-training-assets',filter:['==',['get','kind'],'medical'],paint:{'circle-radius':9,'circle-color':'#ef4444','circle-stroke-color':'#fee2e2','circle-stroke-width':2}});
    map.addLayer({id:'training-medical-labels',type:'symbol',source:'swat-training-assets',filter:['==',['get','kind'],'medical'],layout:{'text-field':['get','label'],'text-size':11,'text-offset':[0,1.5],'text-anchor':'top','text-allow-overlap':false,'text-ignore-placement':false},paint:{'text-color':'#fee2e2','text-halo-color':'#450a0a','text-halo-width':1.5}});
    map.addLayer({id:'training-evacuation-route',type:'line',source:'swat-training-assets',filter:['==',['get','kind'],'evacuation'],layout:{'line-cap':'round','line-join':'round'},paint:{'line-color':'#facc15','line-width':4,'line-dasharray':[2,1],'line-opacity':.95}});
    // Keep all scenario-only overlays hidden until the operator starts the exercise.
    const trainingLayerIds=['osm-impacted-buildings-3d','training-impact-zones','training-impact-outline',
      'training-building-points','training-building-labels','training-rescue-points','training-rescue-labels',
      'training-shelter-points','training-shelter-labels','training-medical-points','training-medical-labels',
      'training-evacuation-route'];
    trainingLayerIds.forEach(id=>{if(map.getLayer(id))map.setLayoutProperty(id,'visibility','none');});



    $('status-map').textContent='Street map active';
    $('status-terrain').textContent='Terrain available · off by default';
    terrainReady=true;
    createThreeDisasterEngine();
    refreshLiveOperations();
    window.setInterval(refreshLiveOperations,15000);
    map.resize();
    window.requestAnimationFrame(()=>map.resize());
  });
  const mapErrorPanel=$('sim-map-error');
  const showMapError=message=>{
    if(!mapErrorPanel)return;
    mapErrorPanel.textContent=message;
    mapErrorPanel.hidden=false;
    $('status-map').textContent='Map rendering issue';
  };
  const mapCanvas=map.getCanvas();
  mapCanvas.addEventListener('webglcontextlost',event=>{
    event.preventDefault();
    showMapError('The device graphics context was interrupted. Keep this page open while the browser attempts to restore the 3D map.');
  });
  mapCanvas.addEventListener('webglcontextrestored',()=>{
    if(mapErrorPanel)mapErrorPanel.hidden=true;
    $('status-map').textContent='Graphics restored · reloading map';
    map.resize();
    map.triggerRepaint();
  });
  map.on('error',event=>{
    if(event&&event.sourceId==='terrainDem')$('status-terrain').textContent='Elevation tile unavailable';
    if(event&&event.sourceId==='osm')$('status-map').textContent='Some street tiles unavailable';
    if(event&&event.sourceId==='satellite'){
      // Keep the reliable street layer visible when the optional imagery provider fails.
      if(map.getLayer('satellite-raster'))map.setLayoutProperty('satellite-raster','visibility','none');
      if($('layer-satellite'))$('layer-satellite').checked=false;
      $('status-map').textContent='Street map active · satellite imagery unavailable';
    }
    if(event&&event.error&&!event.sourceId){
      console.error('RescueIQ 3D map rendering error:',event.error);
      showMapError('3D map could not finish loading. Check WebGL support, browser graphics settings and internet access, then refresh this page.');
    }
  });
  let terrainAligned=false;
  map.on('idle',()=>{
    if(!terrainReady||terrainAligned)return;
    if(threeDDisaster&&typeof threeDDisaster.refreshTerrain==='function'){
      threeDDisaster.refreshTerrain();
      terrainAligned=true;
    }
  });
  $('sim-load-area').addEventListener('click',()=>{
    const selected=locations[$('sim-location').value]||locations.swat;
    $('map-location-title').textContent=selected.title;
    setBuildingsVisibility(false);
    map.flyTo({center:selected.center,zoom:selected.zoom,pitch:52,bearing:-18,duration:1800});
  });
  $('sim-location').addEventListener('change',()=>{
    const selected=locations[$('sim-location').value]||locations.swat;
    $('map-location-title').textContent=selected.title;
    setBuildingsVisibility(false);
    setBuildingsStatus('Not loaded for selected area');
  });
  $('layer-terrain').addEventListener('change',event=>{
    map.setTerrain(event.target.checked?{source:'terrainDem',exaggeration:1.0}:null);
  });
  $('layer-satellite').addEventListener('change',event=>{
    const satelliteOn=event.target.checked;
    map.setLayoutProperty('satellite-raster','visibility',satelliteOn?'visible':'none');
    map.setLayoutProperty('osm-raster','visibility',satelliteOn?'none':'visible');
    $('status-map').textContent=satelliteOn?'Satellite layer selected':'Street map selected';
  });
  $('layer-live-incidents').addEventListener('change',event=>{
    ['live-incident-points','live-incident-labels'].forEach(id=>map.setLayoutProperty(id,'visibility',event.target.checked?'visible':'none'));
    if(event.target.checked)refreshLiveOperations();
  });
  $('layer-live-teams').addEventListener('change',event=>{
    ['live-team-points','live-team-labels'].forEach(id=>map.setLayoutProperty(id,'visibility',event.target.checked?'visible':'none'));
    if(event.target.checked)refreshLiveOperations();
  });
  $('layer-hillshade').addEventListener('change',event=>{
    if(map.getLayer('terrain-hillshade'))map.setLayoutProperty('terrain-hillshade','visibility',event.target.checked?'visible':'none');
  });
  const setLayerVisibility=(ids,visible)=>ids.forEach(id=>{if(map.getLayer(id))map.setLayoutProperty(id,'visibility',visible?'visible':'none');});
  $('layer-impact-zones').addEventListener('change',event=>setLayerVisibility(['training-impact-zones','training-impact-outline','training-evacuation-route'],event.target.checked&&floodVisible));
  $('layer-buildings').addEventListener('change',event=>setLayerVisibility(['training-building-points','training-building-labels'],event.target.checked&&floodVisible));
  $('layer-rescue-units').addEventListener('change',event=>setLayerVisibility(['training-rescue-points','training-rescue-labels','training-shelter-points','training-shelter-labels','training-medical-points','training-medical-labels'],event.target.checked&&floodVisible));
  $('layer-osm-buildings').addEventListener('change',event=>{
    if(event.target.checked)loadOsmBuildings();
    else setBuildingsVisibility(false);
  });
  $('layer-road-bridge').addEventListener('change',event=>{
    setLayerVisibility(['training-road-lines','training-bridge-lines','training-bridge-points','training-bridge-labels'],event.target.checked&&floodVisible);
    if(threeDDisaster)threeDDisaster.setBridgeVisibility(event.target.checked);
  });
  $('layer-affected-buildings').addEventListener('change',event=>{
    if(map.getLayer('osm-impacted-buildings-3d'))map.setLayoutProperty('osm-impacted-buildings-3d','visibility',event.target.checked&&floodVisible?'visible':'none');
  });

  ['boats','helicopter','truck'].forEach(name=>{
    const control=$('asset-'+name);
    if(control)control.addEventListener('change',event=>{
      if(threeDDisaster)threeDDisaster.setAssetVisibility(name,event.target.checked);
    });
  });

  const floodButton=$('sim-run-flood');
  const stopFlood=()=>{
    floodVisible=false;
    ['training-flood-extent','training-flood-edge','training-flood-flow'].forEach(id=>{if(map.getLayer(id))map.setLayoutProperty(id,'visibility','none');});
    ['osm-impacted-buildings-3d','training-impact-zones','training-impact-outline','training-building-points','training-building-labels',
      'training-rescue-points','training-rescue-labels','training-shelter-points','training-shelter-labels',
      'training-medical-points','training-medical-labels','training-evacuation-route','training-road-lines','training-bridge-lines','training-bridge-points','training-bridge-labels']
      .forEach(id=>{if(map.getLayer(id))map.setLayoutProperty(id,'visibility','none');});
    if(floodAnimation){clearInterval(floodAnimation);floodAnimation=null;}
    window.RescueAudio&&RescueAudio.stop('flood');
    if(threeDDisaster)threeDDisaster.stop();
    if(floodButton)floodButton.textContent='Run 3D flood simulation';
  };
  if(floodButton)floodButton.addEventListener('click',()=>{
    if(floodVisible){stopFlood();return;}
    if($('sim-location').value!=='swat'){
      $('sim-flood-note').textContent='This illustrative training overlay is currently configured for the Mingora area only.';
      return;
    }
    if(activeScenarioOverlay)hideScenarioOverlay();
    floodVisible=true;
    window.RescueAudio&&RescueAudio.play('flood');
    // Fetch mapped building footprints when the operator starts the training exercise.
    // OSM heights can be estimated; these are visualization assets, not verified damage records.
    if($('layer-osm-buildings').checked&&!osmBuildingsVisible&&!osmBuildingsLoading)loadOsmBuildings();
    // Begin with a narrow channel so the 2D boundary and 3D water mesh start together.
    map.getSource('swat-training-flood').setData(buildTrainingFloodData(55/111320));
    ['training-flood-extent','training-flood-edge','training-flood-flow'].forEach(id=>map.setLayoutProperty(id,'visibility','visible'));
    if(threeDDisaster)threeDDisaster.start();
    floodButton.textContent='Stop 3D flood simulation';
    $('sim-flood-note').textContent='Illustrative training overlay only — not a measured or forecast flood boundary.';
    // Expand the mapped flood boundary smoothly and monotonically.
    // Its width follows the 3D water mesh (55m -> 125m); it never contracts.
    const floodStartedAt=performance.now();
    let lastGeojsonUpdate=0;
    floodAnimation=setInterval(()=>{
      const elapsed=(performance.now()-floodStartedAt)/1000;
      const progress=Math.min(1,elapsed/41);
      const eased=1-Math.pow(1-progress,2);
      const halfWidthMeters=55+(70*eased);
      const halfWidthDegrees=halfWidthMeters/111320;
      if(performance.now()-lastGeojsonUpdate>=420||progress>=1){
        map.getSource('swat-training-flood').setData(buildTrainingFloodData(halfWidthDegrees));
        lastGeojsonUpdate=performance.now();
      }
      map.setPaintProperty('training-flood-extent','fill-opacity',0.30);
      map.setPaintProperty('training-flood-flow','line-width',9+eased*4);
      if(progress>=1){
        clearInterval(floodAnimation);
        floodAnimation=null;
      }
    },160);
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
  const scenarioRunButton=$('sim-run-scenario');
  let activeScenarioOverlay=false;
  const scenarioNames={
    landslide:'Landslide training overlay enabled. Purple footprints are illustrative slope-failure and debris-runout zones, not a geotechnical forecast.',
    earthquake:'Earthquake training overlay enabled. Amber footprints are hypothetical exercise zones, not predicted shaking or verified building damage.',
    fire:'Animated fire-response exercise: illustrative flames flicker and smoke rises from training fire points. Not a live fire report or spread forecast.',
    collapse:'Animated building-collapse exercise: a fictional multi-storey structure breaks apart, falls and settles into a rubble pile with a dust cloud. Not verified damage.',
    accident:'Animated road-accident exercise: two training vehicles approach, collide, scatter debris and raise a dust cloud. Fictional event, not a live crash report.',
    security:'Animated security-response exercise: checkpoint barriers, flashing warning beacons and expanding radar pulses mark a fictional restricted training zone. Not a live security event.'
  };
  const hideScenarioOverlay=()=>{
    activeScenarioOverlay=false;
    window.RescueAudio&&RescueAudio.stopAll();
    if(threeDDisaster&&threeDDisaster.stopLandslide)threeDDisaster.stopLandslide();
    if(threeDDisaster&&threeDDisaster.stopFire)threeDDisaster.stopFire();
    if(threeDDisaster&&threeDDisaster.stopCollapse)threeDDisaster.stopCollapse();
    if(threeDDisaster&&threeDDisaster.stopAccident)threeDDisaster.stopAccident();
    if(threeDDisaster&&threeDDisaster.stopSecurity)threeDDisaster.stopSecurity();
    if(threeDDisaster&&threeDDisaster.hideResponseFleets)threeDDisaster.hideResponseFleets();
    stopEarthquakeEffect();
    ['scenario-training-fill','scenario-training-outline','scenario-training-labels'].forEach(id=>{
      if(map.getLayer(id))map.setLayoutProperty(id,'visibility','none');
    });
    if(scenarioRunButton){
      const selected=$('sim-scenario').value;
      const labels={landslide:'Landslide',earthquake:'Earthquake',fire:'Fire',collapse:'Building collapse',accident:'Road accident',security:'Security emergency'};
      scenarioRunButton.textContent=selected==='flood'?'Select a disaster scenario':'Run '+(labels[selected]||'selected disaster')+' scenario';
      scenarioRunButton.hidden=selected==='flood';
    }
  };
  if(scenarioRunButton)scenarioRunButton.addEventListener('click',()=>{
    const selected=$('sim-scenario').value;
    if(selected==='flood'){
      $('sim-flood-note').textContent='Use the dedicated 3D flood simulation control below. Flood animation is currently configured for the Mingora training area.';
      return;
    }
    if($('sim-location').value!=='swat'){
      $('sim-flood-note').textContent='These scenario training footprints are currently configured for the Mingora area only. Select Swat Valley · Mingora area.';
      return;
    }
    if(activeScenarioOverlay){hideScenarioOverlay();return;}
    if(floodVisible)stopFlood();
    if(!map.isStyleLoaded()){
      $('sim-flood-note').textContent='Map is still loading. Please try again in a moment.';
      return;
    }
    activeScenarioOverlay=true;
    if(threeDDisaster&&threeDDisaster.showResponseFleet)threeDDisaster.showResponseFleet(selected);
    if(threeDDisaster&&selected==='landslide')threeDDisaster.startLandslide();
    if(threeDDisaster&&selected==='fire')threeDDisaster.startFire();
    if(threeDDisaster&&selected==='accident'){
      map.flyTo({center:[72.3602,34.7717],zoom:16.8,pitch:60,bearing:-18,duration:1900});
      map.once('moveend',()=>threeDDisaster.startAccident());
    }
    if(selected==='security'){
      map.flyTo({center:[72.35515,34.7750],zoom:15.5,pitch:56,bearing:-12,duration:1700});
      map.once('moveend',()=>{if(threeDDisaster)threeDDisaster.startSecurity();});
    }
    if(threeDDisaster&&selected==='collapse'){
      map.flyTo({center:[72.3705,34.7975],zoom:17.1,pitch:68,bearing:-18,duration:1800});
      map.once('moveend',()=>threeDDisaster.startCollapse());
    }
    ['scenario-training-fill','scenario-training-outline','scenario-training-labels'].forEach(id=>{
      if(map.getLayer(id)){
        map.setFilter(id,['==',['get','scenario'],selected]);
        map.setLayoutProperty(id,'visibility','visible');
      }
    });
    if(selected==='landslide')map.flyTo({center:[72.3505,34.7987],zoom:14.4,pitch:58,bearing:-16,duration:1500});
    if(selected==='earthquake')map.flyTo({center:[72.36,34.797],zoom:13.2,pitch:58,bearing:-16,duration:1500});
    if(selected==='fire')map.flyTo({center:[72.3550,34.8020],zoom:14.4,pitch:58,bearing:-16,duration:1500});
    if(selected==='earthquake')map.once('moveend',startEarthquakeEffect);
    $('sim-flood-note').textContent=scenarioNames[selected]||'Illustrative training overlay enabled.';
    scenarioRunButton.textContent='Stop '+selected+' scenario';
  });
  $('sim-scenario').addEventListener('change',event=>{
    // Changing the selector is a hard boundary between exercises: stop every prior fleet.
    if(floodVisible)stopFlood();
    if(activeScenarioOverlay)hideScenarioOverlay();
    else if(threeDDisaster)threeDDisaster.hideResponseFleets();
    const names={flood:['Flash flood','Training-only flood overlay available for the Mingora area. It is illustrative and is not a live flood observation or forecast.'],landslide:['Landslide','Animated training exercise: rocks and debris tumble down an illustrative hillside with a moving dust plume and runout path. Not a real-time landslide forecast.'],earthquake:['Earthquake','Prepare an earthquake-response scenario. No structural damage or seismic prediction is active yet.'],fire:['Wildfire / fire','Animated training exercise: visible flames and rising smoke at illustrative fire points. Not a live fire report or spread forecast.'],collapse:['Building collapse','Animated training exercise: a fictional multi-storey building collapses into scattered rubble with a rising dust cloud. Not a real damage assessment.'],accident:['Road accident','Animated training exercise: two detailed vehicles collide on the marked road, scatter debris and raise a dust cloud. Not a real crash report.'],security:['Security emergency','Animated training checkpoint with moving barrier arms, flashing warning beacons and expanding radar pulses. Fictional exercise only; no live security event data is connected.']};
    const item=names[event.target.value]||names.flood;
    $('brief-title').textContent=item[0];$('brief-description').textContent=item[1];
    if(scenarioRunButton){
      const labels={landslide:'Landslide',earthquake:'Earthquake',fire:'Fire',collapse:'Building collapse',accident:'Road accident',security:'Security emergency'};
      const selected=event.target.value;
      scenarioRunButton.hidden=selected==='flood';
      scenarioRunButton.textContent=selected==='flood'?'Select a disaster scenario':'Run '+(labels[selected]||'selected disaster')+' scenario';
    }
  });
  window.addEventListener('resize',()=>map.resize());
})();