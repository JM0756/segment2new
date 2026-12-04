function createConduitBoard(buildWave,config,stage=1){
  const round=buildWave(Math.max(1,stage),config.mechanics.samples,config.mechanics.pace);
  const nodes=config.environment?.fixtures?.nodes||{};
  const world=typeof module==='undefined'?ProceduralWorld:require('./procedural_world');
  round.conduitPalette=world.conduitPalette(config.environment);
  round.fixtures={};
  const points=round.state.points;
  for(const id of Object.keys(points))if(nodes[id])round.fixtures[id]=nodes[id];
  // Move whole rails together. Keep their order and clearance even when an old
  // level puts several controls at the same authored coordinate.
  for(const [axis,key] of ['x','y'].entries()){
    const lanes=[...new Set(Object.values(points).map(p=>p[axis]))].sort((a,b)=>a-b);
    const offsets=new Map();
    for(const [i,lane] of lanes.entries()){
      const requested=Object.keys(points).filter(id=>points[id][axis]===lane && Number.isFinite(nodes[id]?.[key]));
      if(!requested.length)continue;
      const target=requested.reduce((sum,id)=>sum+nodes[id][key],0)/requested.length;
      const lower=i?lane-(lane-lanes[i-1])*.24:.045;
      const upper=i+1<lanes.length?lane+(lanes[i+1]-lane)*.24:.955;
      offsets.set(lane,Math.max(lower,Math.min(upper,target)));
    }
    for(const point of Object.values(points))point[axis]=offsets.get(point[axis])??point[axis];
  }
  return round;
}

// Elbows are clipped in screen pixels so the bevel stays 45° at every aspect ratio.
function conduitTrack(points,from,to,w,h){
  const [a,b]=[from,to].map(id=>[points[id][0]*w,points[id][1]*h]);
  if(a[0]===b[0]||a[1]===b[1])return [a,b];
  const corner=to==='sink'?[a[0],b[1]]:[b[0],a[1]];
  const bevel=Math.min(8,Math.abs(b[0]-a[0])/2,Math.abs(b[1]-a[1])/2);
  return [a,corner.map((v,i)=>v+Math.sign(a[i]-v)*bevel),
    corner.map((v,i)=>v+Math.sign(b[i]-v)*bevel),b];
}
function packetPosition(track,t){
  const lengths=track.slice(1).map(([x,y],i)=>Math.hypot(x-track[i][0],y-track[i][1]));
  let remaining=t*lengths.reduce((sum,n)=>sum+n,0);
  for(let i=0;i<lengths.length;i++){
    const [x,y]=track[i],dx=track[i+1][0]-x,dy=track[i+1][1]-y;
    if(remaining<=lengths[i]||i===lengths.length-1){
      const f=remaining/(lengths[i]||1);
      return {x:x+dx*f,y:y+dy*f,dx,dy};
    }
    remaining-=lengths[i];
  }
}
const switchPresses=new WeakMap();
function drawPipeline(ctx,round,w,h,theme,now,target){
  const {state:s,hop}=round,points=s.points;
  const active=new Map();let node='emit',distance=0;
  while(s.exits[node]){
    const dest=round.next(node),track=conduitTrack(points,node,dest,w,h);
    active.set(node+'-'+dest,distance);
    for(let i=1;i<track.length;i++)distance+=Math.hypot(track[i][0]-track[i-1][0],track[i][1]-track[i-1][1]);
    node=dest;
  }
  const colors=[theme.lowColor,theme.highColor,'#f5baca'];
  for(const [from,dests] of Object.entries(s.exits)){
    if(!points[from]||!round.fixtures[from])continue;
    for(const to of dests){
      if(!round.fixtures[to])continue;
      const track=conduitTrack(points,from,to,w,h);
      const edge=from+'-'+to;let offset=active.get(edge)||0;
      for(let i=1;i<track.length;i++){
        ProceduralSprites.drawConduit(ctx,...track[i-1],...track[i],{palette:round.conduitPalette,offset,now,active:active.has(edge)});
        offset+=Math.hypot(track[i][0]-track[i-1][0],track[i][1]-track[i-1][1]);
      }
    }
  }
  const labels={emit:theme.emitterLabel,low:theme.coreALabel,high:theme.coreBLabel,sink:theme.sinkLabel};
  const occupied=[],badges=[];
  for(const [id,[u,v]] of Object.entries(points)){
    const node=round.fixtures[id];
    if(!node)continue;
    const x=u*w,y=v*h;
    const options={...node,id,accent:id==='sink'?'#ffbd70':colors[Number(id==='high')],now,active:target===id,
      pressed:s.time-(switchPresses.get(round)?.[id]??-Infinity)<.16,state:s.switches[id]};
    let half=16,height=14;
    if(node.role==='emitter'){
      ProceduralSprites.drawEmitterTower(ctx,x,y,options);half=18;height=40;
    }else if(node.role==='sink'){
      ProceduralSprites.drawGroundSink(ctx,x,y,options);half=19;
    }else if(node.role==='receiver'){
      ProceduralSprites.drawTerminalConsole(ctx,x,y,{...options,band:Number(id==='high')});half=24;height=30;
    }else if(node.role==='filter')ProceduralSprites.drawFilterNode(ctx,x,y,options);
    else if(node.role==='switch')ProceduralSprites.drawSwitchPad(ctx,x,y,{...options,state:id==='A'?options.state:options.state?2:Number(id==='C')});
    else continue;
    const destination={point:{x:u,y:v},action:id in s.switches?'interact':''};
    occupied.push({...ProceduralSprites.footprint(x,y,half,height),destination});
    const label=labels[id]||node.label||id+(['FLT','INV'].includes(id)?(options.state?' ON':' OFF'):'');
    badges.push({x,y:y+15,label:(target===id?'[E] ':'')+label,destination});
  }
  for(const p of s.pulses){
    const t=Math.min(1,(s.time-p.depart)/hop),band=p.inverted?1-p.band:p.band;
    const pos=packetPosition(conduitTrack(points,p.from,p.to,w,h),t);
    ProceduralSprites.drawSignalPulse(ctx,pos.x,pos.y,{...pos,band,dirty:p.dirty,accent:colors[band],now});
  }
  if(s.event&&s.time-s.event.time<1){
    const [x,y]=points[s.event.to];
    badges.unshift({x:x*w,y:y*h-47,label:s.event.text});
  }
  return {occupied,badges};
}

if(typeof module!=='undefined')module.exports={createConduitBoard,drawPipeline,conduitTrack};
