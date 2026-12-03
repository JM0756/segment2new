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

test('period, botanical, lab and orbital handlers have distinct silhouettes',()=>{
  const suits=['noir_street','conservatory','industrial_lab','space_observatory'].map(sceneType=>
    paint(sprites.drawHandlerAvatar,{environment:{sceneType}}));
  assert.equal(new Set(suits).size,4);
  assert.equal(paint(sprites.drawHandlerAvatar,{titleScreen:{artStyle:'noir_brass'}}),suits[0]);
  assert.equal(sprites.avatarStyle({environment:{sceneType:'space_observatory'},theme:{title:'Neighborhood Market'}}),'civilian');
  assert.equal(sprites.avatarStyle({theme:{setting:'An orchard in spring'}}),'naturalist');
  assert.equal(suits[0].includes(JSON.stringify(['fillRect','#101c2b',-5,-30,16,7])),false);
  assert.ok(suits[3].includes(JSON.stringify(['fillRect','#101c2b',-5,-30,16,7])));
});

test('bay check-in counter and class label clear the console at every tally',()=>{
  const {ctx}=surface();ctx.imageSmoothingEnabled=false;ctx.arc=()=>{};
  for(const count of [0,1,12,99]){
    const tally=sprites.drawBayTally(ctx,150,120,count,200,'#ace');
    const consoleBox=sprites.footprint(150,120,24,44);
    const label=sprites.drawWorldLabel(ctx,150,135,'01 · Field Agent',{width:300,height:190},[tally,consoleBox]);
    assert.ok(tally.y+tally.height<consoleBox.y && consoleBox.y+consoleBox.height<label.y);
  }
});

test('only the classifier controller exposes an escort link',()=>{
  const world=require('../Feature-Classifier/source/default.json').world_physics;
  for(const kind of Object.keys(require('../floor_plans.json'))){
    const pilot=engine.controller(world,undefined,kind);
    if(kind==='classifier'){pilot.inspect();assert.equal(pilot.tethered,true);}
    else for(const key of ['tethered','specimen','inspect','release','follow'])assert.equal(key in pilot,false,kind);
  }
});

test('checkpoint evaluation sweeps in-place records and reports all four outcomes',()=>{
  const round=require('../Alert-Dial/source/game').createRound({theme:{options:['Clear','Incident']},
    mechanics:{records:[[1,0],[2,1],[3,0],[4,1]],cutoffs:[1,3]}});
  round.tune(1);
  assert.equal(round.view().calibration.evaluated,false);
  const result=round.submit(),state=round.view().calibration;
  assert.equal(result.actor,undefined);assert.equal(result.calibration,true);assert.equal(state.cutoff,3);
  const {ctx,calls}=surface();ctx.arc=()=>{};ctx.imageSmoothingEnabled=false;
  const render=t=>sprites.drawCalibration(ctx,600,220,state,t,900,'#abc',[],{width:600,height:220});
  render(.3);const early=calls.find(call=>call[0]==='moveTo');
  calls.length=0;render(1);
  assert.ok(calls.find(call=>call[0]==='moveTo')[2]>early[2]);
  for(const status of ['ALERT · HIT','FALSE ALARM','CLEARED','MISSED'])
    assert.ok(calls.some(([op,line])=>op==='text' && line.endsWith(status)));
});

test('divers and non-orbital personnel use human clothing and scene-specific silhouettes',()=>{
  const styles=new Set();
  for(const [sceneType,expected] of [['abyssal_reef','diver'],['noir_street','detective'],['conservatory','naturalist']]){
    const config={environment:{sceneType},theme:{options:['Field Agent','Field Specimen']}};
    const spec=sprites.visualFor(config,0);
    assert.equal(spec.characterStyle,expected);
    styles.add(paint(sprites.drawHandlerAvatar,config));
    const person=paint(sprites.drawProceduralEntity,{...spec,silhouette:'biped'});
    const animal=paint(sprites.drawProceduralEntity,{...spec,silhouette:'legged'});
    assert.notEqual(person,animal);
    assert.ok(!person.includes(JSON.stringify(['fillRect','#101c2b',-6,-33,16,5])));
  }
  assert.equal(styles.size,3);
});
