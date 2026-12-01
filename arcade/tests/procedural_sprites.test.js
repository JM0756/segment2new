const test=require('node:test'),assert=require('node:assert/strict');
const sprites=require('../procedural_sprites'),engine=require('../world_engine');

// Record logical drawing commands before projection onto the display canvas.
function surface(){
  const calls=[],stack=[];
  const ctx={imageSmoothingEnabled:true,globalAlpha:1,
    save(){stack.push({imageSmoothingEnabled:this.imageSmoothingEnabled,globalAlpha:this.globalAlpha});},
    restore(){assert.ok(stack.length);Object.assign(this,stack.pop());},
    measureText(text){return {width:6*text.length};},
    fillText(text,x,y){calls.push(['text',text,x,y]);}
  };
  for(const op of ['translate','scale','fillRect','beginPath','moveTo','lineTo','fill','stroke','clip','drawImage']){
    ctx[op]=(...args)=>{
      if(op!=='drawImage')assert.ok(args.every(Number.isFinite),op+' coordinates');
      if(['translate','fillRect','moveTo','lineTo'].includes(op))assert.ok(args.every(Number.isInteger),op+' pixel grid');
      if(['fillRect','drawImage','stroke','fill'].includes(op))assert.equal(ctx.imageSmoothingEnabled,false);
      calls.push([op,ctx.fillStyle??'',...args]);
    };
  }
  return {ctx,calls,stack};
}
function paint(method,options){
  const {ctx,calls,stack}=surface();
  method(ctx,10.4,30.8,options);
  assert.equal(stack.length,0);assert.equal(ctx.imageSmoothingEnabled,true);
  assert.ok(calls.filter(c=>c[0]==='fillRect'||c[0]==='fill').length>=8);
  return JSON.stringify(calls);
}

test('consoles, emitters, scanners and domain controls produce distinct shaded machines and live displays',()=>{
  const frames=[
    paint(sprites.drawEmitterTower,{}),paint(sprites.drawScannerPad,{now:500}),
    paint(sprites.drawGroundSink,{}),paint(sprites.drawControlStation,{kind:'threshold'}),
    paint(sprites.drawControlStation,{kind:'reward'}),paint(sprites.drawControlStation,{kind:'audit'}),
    ...[{}, {band:0},{band:1},{band:0,now:1000}].map(o=>paint(sprites.drawTerminalConsole,o))
  ];
  assert.equal(new Set(frames).size,frames.length);
  assert.notEqual(paint(sprites.drawScannerPad,{now:0}),paint(sprites.drawScannerPad,{now:250}));
});
test('route arrows, filter states and presses change the switch drawing',()=>{
  const draw=o=>paint(sprites.drawSwitchPad,o);
  assert.equal(new Set([draw({state:0}),draw({state:1}),draw({state:2}),draw({state:2,pressed:true})]).size,4);
  const filter=o=>paint(sprites.drawFilterNode,o);
  assert.equal(new Set([filter({}),filter({state:1}),filter({id:'INV'}),filter({pressed:true})]).size,4);
});
test('props, handlers, specimens and packets retain their distinct silhouettes and cues',()=>{
  const props=['server pylon','botanical planter','dock barrel','freight crate','coral outcrop','bulkhead'];
  assert.equal(new Set(props.map(name=>paint(sprites.drawPropObstacle,{item:{name},sceneType:'noir_street'}))).size,props.length);
  const specimens=['Silver Fern','Clockwork Mimic','Moon Jellyfish','Survey Report','Data Core','Station Crew'];
  assert.equal(new Set(specimens.map(name=>paint(sprites.drawSpecimenFallback,{name}))).size,specimens.length);
  const avatar=o=>paint(sprites.drawHandlerAvatar,o);
  assert.equal(new Set([avatar({}),avatar({now:500}),avatar({facing:-1}),avatar({moving:true,now:100})]).size,4);
  const pulse=o=>paint(sprites.drawSignalPulse,o);
  assert.equal(new Set([pulse({}),pulse({band:1}),pulse({band:2}),pulse({dirty:true}),pulse({dx:-1})]).size,5);
});
test('vent chevrons use the physics corridor in tile space on a nonsquare deck',()=>{
  const w=503,h=209,v={x:.42,y:.51,dx:.6,dy:-.8,width:1.55,length:3.2,active:true};
  const {ctx,calls}=surface();
  sprites.drawVentGrate(ctx,v,w,h,{now:0});
  const firstStroke=calls.findIndex(c=>c[0]==='stroke');
  const coords=(along,across)=>{
    const p=engine.flowPoint(v,along,across);
    return [Math.round(p.x*w),Math.round(p.y*h)];
  };
  assert.deepEqual(calls[firstStroke-2].slice(2),coords(0,-v.width/2));
  assert.deepEqual(calls[firstStroke-1].slice(2),coords(.25,0));
  assert.equal(calls.filter(c=>c[0]==='stroke').length,10);
  calls.length=0;sprites.drawVentGrate(ctx,{...v,active:false},w,h);
  assert.equal(calls.filter(c=>c[0]==='stroke').length,0);
  assert.ok(calls.some(c=>c[0]==='fillRect'));
});
test('badges stay within deck bounds, clear nearby hardware and each other, and retain distinctive suffixes',()=>{
  const {ctx,calls}=surface(),bounds={x:7,y:3,width:230,height:80};
  const machine={x:80,y:48,width:45,height:23},occupied=[machine];
  for(const [x,name] of [[0,'Deep Sky Signal Array Alpha'],[112,'Deep Sky Signal Array Beta'],[260,'Side Bay']]){
    const first=calls.length;
    const b=sprites.drawWorldLabel(ctx,x,58,name,bounds,occupied,104);
    assert.ok(b);
    assert.ok(b.x>=bounds.x && b.y>=bounds.y && b.x+b.width<=bounds.x+bounds.width && b.y+b.height<=bounds.y+bounds.height);
    for(const other of occupied.slice(0,-1))assert.ok(b.x>=other.x+other.width || b.x+b.width<=other.x ||
      b.y>=other.y+other.height || b.y+b.height<=other.y);
    const lines=calls.slice(first).filter(c=>c[0]==='text').map(c=>c[1]);
    assert.equal(lines.join(' '),name);
  }
  assert.equal(sprites.drawWorldLabel(ctx,0,0,'Too small',{width:2,height:2}),null);
});

test('badges preserve a full unbroken identifier and text on both sides of a dash',()=>{
  for(const name of ['SpectrophotometerCalibrationReference','East Survey — Extended Reference Station']){
    const {ctx,calls}=surface(),bounds={width:110,height:48};
    const box=sprites.drawWorldLabel(ctx,108,46,name,bounds);
    assert.ok(box.x>=0 && box.x+box.width<=bounds.width && box.y+box.height<=bounds.height);
    assert.equal(calls.filter(call=>call[0]==='text').map(call=>call[1]).join(' '),name);
  }
});

test('composable entities and props preserve the requested silhouette, material and readable scale',()=>{
  for(const method of [sprites.drawProceduralEntity,sprites.drawProceduralProp]){
    const render=spec=>{
      const {ctx,calls}=surface();
      method(ctx,40,80,{primaryColor:'#658a9b',secondaryColor:'#344452',accentColor:'#f3d586',...spec});
      assert.ok(calls.some(([op,,sx,sy])=>op==='scale' && sx>=1.6 && sy>=1.6));
      return JSON.stringify(calls);
    };
    const forms=['branched','legged','domed','crystalline','spire','biped','vessel'];
    assert.equal(new Set(forms.map(silhouette=>render({category:'organic',silhouette}))).size,forms.length);
    const categories=['organic','construct','creature','artifact','console'];
    assert.equal(new Set(categories.map(category=>render({category,silhouette:'domed'}))).size,categories.length);
    assert.notEqual(render({hasGlow:true,accessoryType:'antenna'}),render({hasGlow:false,accessoryType:'band'}));
  }
});
