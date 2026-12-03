// Switch positions are sampled only as a packet crosses the node.
function conduitWave(stage,samples,pace){
  const points={emit:[.08,.12],FLT:[.31,.12],A:[.5,.55],
    low:[.06,.55],high:[.94,.55],sink:[stage===1?.76:.5,.94]};
  const switches={A:0,FLT:0};
  const exits={emit:['FLT'],FLT:['A'],A:['low','high','sink']};
  if(stage>=2){
    points.B=[.28,.55];points.C=[.72,.55];
    switches.B=0;switches.C=0;
    exits.A=['B','C','sink'];exits.B=['low','sink'];exits.C=['high','sink'];
  }
  if(stage>=3){
    points.INV=[.57,.12];switches.INV=0;
    exits.FLT=['INV'];exits.INV=['A'];
    points.A[0]=points.INV[0];points.sink[0]=points.A[0];
  }
  const total=10+stage*2,interval=3.6/Math.sqrt(pace),hop=1.15;
  const packets=Array.from({length:total},(_,i)=>({
    band:i%5===3?2:samples[i%samples.length],dirty:i%4===2&&i%5!==3,
    shifted:stage===3&&i>=total/2,spawn:1+i*interval
  }));
  const state={time:0,total,spawned:0,resolved:0,score:0,good:0,buffers:[0,0],heat:[0,0],
    pulses:[],switches,points,exits,done:false,stars:0,snr:100,event:null,shift:false};
  function next(node){return exits[node][exits[node].length===1?0:switches[node]];}
  function resolve(p){
    const sink=p.to==='sink',side=Number(p.to==='high');
    const hit=!sink&&!p.dirty&&side===p.band&&!p.inverted;
    const ok=sink?p.band===2:hit;
    if(hit){state.buffers[side]++;state.score+=100;}
    if(!sink&&!hit)state.heat[side]++;
    state.resolved++;if(ok)state.good++;
    state.snr=Math.round(100*state.good/state.resolved);
    state.event={time:state.time,to:p.to,ok,text:hit?'+100':sink?(ok?'GROUNDED':'WASTED SIGNAL'):
      p.dirty||p.band===2?'STATIC NOISE!':'WRONG CORE!'};
    state.done=state.heat.includes(5)||state.resolved===total;
    if(state.done&&!state.heat.includes(5)){
      const hits=state.buffers[0]+state.buffers[1];
      state.stars=state.snr>=90&&hits>=total*.65?3:state.snr>=70&&hits>=total*.45?2:1;
    }
  }
  function tick(dt){
    if(state.done)return;
    state.time+=dt;
    while(state.spawned<total&&packets[state.spawned].spawn<=state.time){
      const packet=packets[state.spawned++];
      state.shift=packet.shifted;
      state.pulses.push({...packet,inverted:packet.shifted&&packet.band!==2,from:'emit',to:'FLT',depart:packet.spawn});
    }
    for(const p of state.pulses){
      while(!p.finished&&state.time>=p.depart+hop){
        if(!exits[p.to]){resolve(p);p.finished=true;break;}
        if(p.to==='FLT'&&switches.FLT)p.dirty=false;
        if(p.to==='INV'&&switches.INV&&p.band!==2)p.inverted=!p.inverted;
        p.from=p.to;p.to=next(p.from);p.depart+=hop;
      }
      if(state.done)break;
    }
    state.pulses=state.pulses.filter(p=>!p.finished);
  }
  function lookahead(){
    const incoming=[];
    const travel=(points.INV?3:2)*hop;
    for(const scheduled of packets){
      const eta=scheduled.spawn+travel-state.time;
      if(eta<0)continue;
      const live=state.pulses.find(p=>p.spawn===scheduled.spawn);
      const inverted=live?.inverted??(scheduled.shifted&&scheduled.band!==2);
      incoming.push({band:inverted?1-scheduled.band:scheduled.band,dirty:live?.dirty??scheduled.dirty,eta});
      if(incoming.length===2)break;
    }
    return incoming;
  }
  return {state,next,tick,hop,lookahead,toggle(id){
    if(id in switches)switches[id]=(switches[id]+1)%(exits[id].length===1?2:exits[id].length);
  }};
}
if(typeof module!=='undefined')module.exports={conduitWave};
