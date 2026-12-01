function createConduitBoard(buildWave,config,stage=1){
  const round=buildWave(Math.max(1,stage),config.mechanics.samples,config.mechanics.pace);
  const nodes=config.environment?.fixtures?.nodes||{};
  round.fixtures={};
  for(const [id,point] of Object.entries(round.state.points)){
    const node=nodes[id];
    if(!node)continue;
    round.fixtures[id]=node;
    point[0]=Math.max(.025,Math.min(.975,node.x??point[0]));
    point[1]=Math.max(.045,Math.min(.955,node.y??point[1]));
  }
  return round;
}

const switchPresses=new WeakMap();
function drawPipeline(ctx,round,w,h,theme,now,target){
  const {state:s,hop}=round,points=s.points;
  const active=new Set();let node='emit';
  while(s.exits[node]){const dest=round.next(node);active.add(node+'-'+dest);node=dest;}
  const colors=[theme.lowColor,theme.highColor,'#f5baca'];
  for(const [from,dests] of Object.entries(s.exits)){
    if(!points[from]||!round.fixtures[from])continue;
    for(const to of dests){
      if(!round.fixtures[to])continue;
      const [x,y]=points[from],[u,v]=points[to];
      ProceduralSprites.drawConduit(ctx,x*w,y*h,u*w,v*h,{accent:colors[0],now,active:active.has(from+'-'+to)});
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
    else if(node.role==='switch')ProceduralSprites.drawSwitchPad(ctx,x,y,options);
    else continue;
    const destination={point:{x:u,y:v},action:id in s.switches?'interact':''};
    occupied.push({...ProceduralSprites.footprint(x,y,half,height),destination});
    const label=node.label||labels[id]||id+(['FLT','INV'].includes(id)?(options.state?' ON':' OFF'):'');
    badges.push({x,y:y+15,label:(target===id?'[E] ':'')+label,destination});
  }
  for(const p of s.pulses){
    const a=points[p.from],b=points[p.to],t=Math.min(1,(s.time-p.depart)/hop);
    const dx=(b[0]-a[0])*w,dy=(b[1]-a[1])*h,band=p.inverted?1-p.band:p.band;
    ProceduralSprites.drawSignalPulse(ctx,a[0]*w+dx*t,a[1]*h+dy*t,{dx,dy,band,dirty:p.dirty,accent:colors[band],now});
  }
  if(s.event&&s.time-s.event.time<1){
    const [x,y]=points[s.event.to];
    badges.unshift({x:x*w,y:y*h-47,label:s.event.text});
  }
  return {occupied,badges};
}

if(typeof module!=='undefined')module.exports={createConduitBoard,drawPipeline};
