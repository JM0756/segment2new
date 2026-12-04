const test=require('node:test'),assert=require('node:assert/strict');
const {conduitWave}=require('../Signal-Sorter/source/game_logic');

test('switch choices latch on crossing and dirty carriers need FLT',()=>{
  function first(stage,settings){
    const wave=conduitWave(stage,[1],1),s=wave.state;
    for(const [node,count] of Object.entries(settings))for(let i=0;i<count;i++)wave.toggle(node);
    wave.tick(1);
    s.pulses[0].dirty=true;
    wave.tick(3*wave.hop+.01);
    const branch=s.pulses[0]?.from;
    wave.tick(wave.hop);
    return {s,branch};
  }
  const left=first(1,{A:1,FLT:1});
  assert.equal(left.s.score,100);assert.equal(left.s.buffers[1],1);
  const right=first(2,{A:1,FLT:1});assert.equal(right.branch,'C');assert.equal(right.s.score,100);
  const dirty=first(2,{A:1});assert.equal(dirty.s.event.text,'STATIC NOISE!');assert.equal(dirty.s.heat[1],1);
  const wasted=first(1,{A:2});assert.equal(wasted.s.event.text,'WASTED SIGNAL');
});

test('five misses overload a core and the stage-three inverter restores shifted carriers',()=>{
  const overload=conduitWave(1,[1],1);
  while(!overload.state.done)overload.tick(.1);
  assert.equal(overload.state.heat[0],5);assert.equal(overload.state.stars,0);
  function lowWave(correctShift){
    const wave=conduitWave(3,[0],1),s=wave.state;
    wave.toggle('FLT');
    let corrected=false;
    while(!s.done){
      // Engage INV after the last unshifted packet has passed the hardware.
      if(correctShift&&!corrected&&s.pulses.some(p=>p.shifted&&p.to==='INV')){
        wave.toggle('INV');corrected=true;
      }
      wave.tick(.05);
    }
    return s;
  }
  const good=lowWave(true),bad=lowWave(false);
  assert.ok(good.shift);assert.equal(good.resolved,good.total);
  assert.ok(good.stars>=1&&good.stars<=3);assert.ok(good.snr>bad.snr&&good.score>bad.score);
});

test('a clean wave sends each carrier to its core and pure noise into ground for three stars',()=>{
  const wave=conduitWave(1,[0,1],1),s=wave.state;
  wave.toggle('FLT');
  while(!s.done){
    const approaching=s.pulses.find(p=>p.to==='A');
    if(approaching)while(s.switches.A!==approaching.band)wave.toggle('A');
    wave.tick(.05);
  }
  assert.equal(s.stars,3);assert.equal(s.snr,100);assert.deepEqual(s.heat,[0,0]);
  assert.equal(s.score,(s.buffers[0]+s.buffers[1])*100);
});

test('the lookahead follows a live carrier through the filter and inverter',()=>{
  const wave=conduitWave(3,[0,1],1);
  wave.toggle('FLT');
  wave.tick(1);
  const carrier=wave.state.pulses[0];
  carrier.dirty=true;
  carrier.inverted=true;
  assert.deepEqual(wave.lookahead().map(p=>[p.band,p.dirty]),[[1,true],[1,false]]);
  wave.tick(wave.hop+.01);
  assert.equal(wave.lookahead()[0].dirty,false);
  wave.toggle('INV');
  wave.tick(wave.hop);
  assert.equal(wave.lookahead()[0].band,0);
});

test('stage tracks and packet routes form a planar bus with chamfered elbows',()=>{
  const {conduitTrack}=require('../signal_board');
  function orientation(a,b,c){return Math.sign((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]));}
  for(const stage of [1,2,3]){
    const {state}=conduitWave(stage,[0,1],1);
    const keys=Object.keys(state.switches).sort();
    assert.deepEqual(keys,[['A','FLT'],['A','B','C','FLT'],['A','B','C','FLT','INV']][stage-1]);
    const segments=[];
    for(const [from,dests] of Object.entries(state.exits))for(const to of dests){
      const track=conduitTrack(state.points,from,to,800,240);
      for(let i=1;i<track.length;i++){
        const a=track[i-1],b=track[i],dx=b[0]-a[0],dy=b[1]-a[1];
        assert.ok(!dx||!dy||Math.abs(Math.abs(dx)-Math.abs(dy))<1e-8);
        for(const [c,d] of segments){
          assert.ok(!(orientation(a,b,c)*orientation(a,b,d)<0 && orientation(c,d,a)*orientation(c,d,b)<0));
          if(!orientation(a,b,c)&&!orientation(a,b,d)){
            const k=dx?0:1;
            assert.ok(Math.min(Math.max(a[k],b[k]),Math.max(c[k],d[k]))<=Math.max(Math.min(a[k],b[k]),Math.min(c[k],d[k])));
          }
        }
        segments.push([a,b]);
      }
    }
  }
});

test('conflicting authored positions preserve the order and clearance of adjacent rails',()=>{
  const {createConduitBoard}=require('../signal_board');
  const nodes=Object.fromEntries(Object.entries(require('../floor_plans.json').sorter.nodes)
    .map(([id,node])=>[id,{...node,x:.5,y:.5}]));
  const board=createConduitBoard(conduitWave,{mechanics:{samples:[0,1],pace:1},environment:{fixtures:{nodes}}},3);
  const {emit,FLT,INV,A,B,C,sink}=board.state.points;
  assert.ok(emit[0]<FLT[0] && FLT[0]<INV[0] && B[0]<A[0] && A[0]<C[0]);
  assert.ok(INV[1]<A[1] && A[1]<sink[1]);
  assert.equal(INV[0],A[0]);assert.equal(A[1],B[1]);assert.equal(B[1],C[1]);
});

test('conduit channels contrast with the actual deck paint across luminance and hue',()=>{
  const {conduitPalette}=require('../procedural_world');
  function luminance(hex){
    const linear=hex.slice(1).match(/../g).map(channel=>{
      const s=parseInt(channel,16)/255;
      return s<=.04045?s/12.92:((s+.055)/1.055)**2.4;
    });
    return linear.reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);
  }
  const colors=['#0c182f','#584134','#f6fbff','#777777','#7e7073'];
  const active=colors.map(floor=>{
    const {active}=conduitPalette({platform:{deckFill:'#222222',material:{primaryColor:floor}}});
    const [dark,light]=[floor,active].map(luminance).sort((a,b)=>a-b);
    assert.ok((light+.05)/(dark+.05)>=4.5, floor+' against '+active);
    return active;
  });
  assert.notEqual(active[0],active[1]);
  assert.notEqual(active[0],active[2]);
});

test('active flow advances toward the selected destination while idle slots hold still',()=>{
  const {drawConduit}=require('../procedural_sprites');
  const palette=require('../procedural_world').conduitPalette({platform:{deckFill:'#edf1f7'}});
  function strokes(active,now,x,to,offset){
    const lines=[];
    const ctx={save(){},restore(){},beginPath(){},moveTo(x,y){this.a=[x,y];},lineTo(x,y){this.b=[x,y];},
      stroke(){lines.push({color:this.strokeStyle,a:this.a,b:this.b,width:this.lineWidth});}};
    drawConduit(ctx,x,0,to,0,{palette,active,now,offset});
    assert.ok(lines.some(line=>line.width===8));
    return lines.filter(line=>line.width===2 && line.color===(active?palette.flow:palette.slot));
  }
  for(const [from,to,sign] of [[0,120,1],[120,0,-1]]){
    const start=strokes(true,100,from,to,0),later=strokes(true,200,from,to,0);
    assert.ok(start.length>2 && start.every(line=>sign*(line.b[0]-line.a[0])>0));
    assert.ok(sign*(later[0].b[0]-start[0].b[0])>0);
    assert.deepEqual(strokes(false,100,from,to,0),strokes(false,200,from,to,0));
  }
  const whole=strokes(true,200,0,120,0).filter(line=>line.b[0]>60);
  assert.deepEqual(strokes(true,200,60,120,60),whole);
});

test('switches light only the continuous emitter route to the chosen core or sink',()=>{
  const {createConduitBoard,drawPipeline,conduitTrack}=require('../signal_board');
  const nodes=require('../floor_plans.json').sorter.nodes;
  const board=createConduitBoard(conduitWave,{mechanics:{samples:[0,1],pace:1},environment:{fixtures:{nodes}}},3);
  const points=board.state.points,active=[];
  const hardware=new Proxy({drawConduit(ctx,x,y,u,v,options){
    if(options.active)active.push({from:[x,y],to:[u,v],offset:options.offset});
  }},{get:(obj,key)=>obj[key]||(()=>({}))});
  const previous=global.ProceduralSprites;
  global.ProceduralSprites=hardware;
  try{
    for(const [a,branch,terminal] of [[0,0,'low'],[0,1,'sink'],[1,0,'high'],[2,0,'sink']]){
      Object.assign(board.state.switches,{A:a,B:branch,C:branch});
      active.length=0;
      drawPipeline({},board,800,240,{},200);
      const route=['emit','FLT','INV','A'];
      if(a<2)route.push(a?'C':'B');
      route.push(terminal);
      let distance=0;
      const expected=[];
      for(let i=1;i<route.length;i++){
        const track=conduitTrack(points,route[i-1],route[i],800,240);
        for(let j=1;j<track.length;j++){
          const from=track[j-1],to=track[j];
          expected.push({from,to,offset:distance});
          distance+=Math.hypot(to[0]-from[0],to[1]-from[1]);
        }
      }
      assert.deepEqual(active.sort((a,b)=>a.offset-b.offset),expected);
    }
  }finally{
    if(previous)global.ProceduralSprites=previous;
    else delete global.ProceduralSprites;
  }
});
