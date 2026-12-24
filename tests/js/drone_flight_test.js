const F=require('../../static/js/drone_flight.js');
const assert=require('assert');
const home={lat:25.396,lng:68.3578};
const d=F.create(home.lat,home.lng,0);
F.takeoff(d); let t=0;
while(d.mode!=='hover'&&t<60){F.step(d,0.05);t+=0.05;}
assert(d.alt===60,'reaches cruise altitude');
const tgt=F.offset(home.lat,home.lng,300,400);          // 500 m away
F.flyTo(d,tgt.lat,tgt.lng);
let maxSpeed=0,maxAccel=0,prev=0,maxTurn=0,ph=d.heading;t=0;
while(!d.arrived&&t<200){F.step(d,0.05);t+=0.05;maxSpeed=Math.max(maxSpeed,d.speed);maxAccel=Math.max(maxAccel,Math.abs(d.speed-prev)/0.05);prev=d.speed;
 maxTurn=Math.max(maxTurn,Math.abs(F.angleDiff(ph,d.heading))/0.05);ph=d.heading;}
assert(d.arrived,'arrives'); assert(F.distance(d,tgt)<2,'lands on target ('+F.distance(d,tgt)+')');
assert(maxSpeed<=14.01,'speed limit '+maxSpeed); assert(maxAccel<=4.6,'accel limit '+maxAccel); assert(maxTurn<=110.5,'turn limit '+maxTurn);
assert(t>500/14,'cannot beat top speed'); assert(Math.abs(d.heading-37)<2,'heading toward NE '+d.heading);
console.log('flight 500 m: %ss, top %sm/s, max accel %s, max turn %sdeg/s, final err %sm',t.toFixed(1),maxSpeed.toFixed(1),maxAccel.toFixed(1),maxTurn.toFixed(0),F.distance(d,tgt).toFixed(2));
F.land(d); while(d.mode!=='landed')F.step(d,0.05); assert(d.alt===0);
const c={lat:25.396,lng:68.3578};
for(const R of [300,500,1500]){const w0=F.lawnmower(c,R,150,0,2),w1=F.lawnmower(c,R,150,1,2);
 for(const p of w0.concat(w1))assert(F.distance(c,p)<=R,'waypoint inside mission boundary');
 // every point of the disk should be within 90 m sensor range of some waypoint (sampled)
 let miss=0,tot=0;for(let x=-R;x<=R;x+=25)for(let y=-R;y<=R;y+=25){if(Math.hypot(x,y)>R-20)continue;tot++;
  const q=F.offset(c.lat,c.lng,x,y);if(!w0.concat(w1).some(p=>F.distance(p,q)<=90))miss++;}
 console.log('R=%d: %d waypoints, uncovered sample points %d/%d',R,w0.length+w1.length,miss,tot);assert(miss/tot<0.03,'coverage');}
assert(F.batteryCost(0)===2&&F.batteryCost(150)===3&&F.batteryCost(5000)===15);
console.log('flight tests OK');
