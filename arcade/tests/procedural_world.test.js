const test = require('node:test');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const world = require('../procedural_world');
const engine = require('../world_engine');

const scenes = ['alpine_night','conservatory','noir_street','abyssal_reef','space_observatory','industrial_lab'];
const patterns = ['grate','pavers','cobble','planks','tiles','circuit'];

// Capture each baked layer independently, including its colors and pixel geometry.
function canvas() {
  const hash = createHash('sha256');
  const stamp = (...args) => hash.update(JSON.stringify(args));
  let stamps=0;
  const ctx = {
    save(){}, restore(){}, beginPath(){}, clip(){},
    moveTo:stamp, lineTo:stamp,
    createLinearGradient(){return {addColorStop:stamp};},
    fillRect(x,y,w,h){
      assert.ok([x,y,w,h].every(Number.isInteger));
      stamp(this.fillStyle,x,y,w,h);stamps++;
    }
  };
  return {getContext:()=>ctx, signature(){assert.ok(stamps>10); return hash.digest('hex');}};
}

test('all six panoramas and surfaces bake distinctly, compose in order and reuse their pixel buffers', () => {
  const skies=new Set(), decks=new Set();
  for(const sceneType of scenes)for(const pattern of patterns){
    const layers=[];
    const renderer=world.createRenderer(560,300,{sceneType,platform:{pattern}},()=>{
      const layer=canvas();layers.push(layer);return layer;
    });
    const draws=[];
    const screen={save(){},restore(){},scale(){},fillRect(){},drawImage(layer){
      assert.equal(this.imageSmoothingEnabled,false);draws.push(layer);
    }};
    renderer.draw(screen,0);
    renderer.draw(screen,1000);
    assert.deepEqual(draws,[...layers,...layers]);
    assert.equal(layers.length,2);
    skies.add(layers[0].signature());
    if(sceneType===scenes[0])decks.add(layers[1].signature());
  }
  assert.equal(skies.size,6);
  assert.equal(decks.size,6);
});

test('palette overrides reach the sky and custom materials select their requested surface',()=>{
  const sky=palette=>{
    const layers=[];
    world.createRenderer(320,180,{sceneType:'space_observatory',palette},()=>{
      const layer=canvas();layers.push(layer);return layer;
    });
    return layers[0].signature();
  };
  for(const key of ['skyTop','skyBottom','horizonPrimary','horizonSecondary','accentGlow']){
    assert.notEqual(sky({}),sky({[key]:'#ff00ff'}));
  }
  assert.equal(world.patternFor({platform:{material:{name:'glass',pattern:'pavers'}}}),'pavers');
  assert.equal(world.patternFor({platform:{material:'wood_deck'}}),'planks');
  assert.equal(world.environment({theme:{title:'Custom workshop'}}).sceneType,'industrial_lab');
});

for(const game of ['Feature-Classifier','Signal-Sorter']){
  test(game+' projects the stage-three walkable plane and hardware inside the chamfered deck',()=>{
    const config=require('../'+game+'/source/level3.json');
    const physical=engine.project(config.tilemap,config.world_physics,false,3);
    const points=[...Object.values(physical.structures),...physical.hazards,...physical.obstacles];
    if(game==='Signal-Sorter'){
      const wave=require('../Signal-Sorter/source/game').createRound(config,3);
      points.push(...Object.values(wave.state.points).map(([x,y])=>({x,y})));
    }
    const player=engine.controller(physical);
    for(const dir of [[1,0],[0,1],[-1,0],[0,-1]]){
      for(let i=0;i<80;i++)player.step(...dir,.1);
      points.push(player.pos());
    }
    for(const [w,h] of [[560,245],[390,740],[1920,1080]])for(const sceneryLayout of ['compact','balanced','panoramic']){
      const env={...world.environment(config),platform:{sceneryLayout}};
      const b=world.getDeckBounds(w,h,env);
      assert.deepEqual(world.createRenderer(w,h,env,canvas).bounds,b);
      assert.ok(b.width>0 && b.height>0 && b.y>h*.29 && b.y+b.height<h);
      assert.ok(Math.abs(2*b.x+b.width-w)<1e-8);
      for(const p of points){
        const x=b.x+p.x*b.width,y=b.y+p.y*b.height;
        assert.ok(x>=b.x && x<b.x+b.width && y>=b.y && y<b.y+b.height);
      }
    }
  });
}

test('every archetype keeps full entity footprints on the deck, including edge spawns and custom switches',()=>{
  const fs=require('node:fs'),path=require('node:path'),plans=require('../floor_plans.json');
  const root=path.resolve(__dirname,'..'),layouts=new Set();
  for(const dir of fs.readdirSync(root).filter(name=>fs.existsSync(path.join(root,name,'source/game.js')))){
    const config=require(path.join(root,dir,'source/level3.json')),plan=plans[config.archetype];
    const physics=structuredClone(config.world_physics);
    physics.hazards=[{x:-2,y:4,dx:0,dy:-1}];
    const map=engine.project(config.tilemap,physics,false,3,2,plan);
    layouts.add(JSON.stringify(Object.values(map.structures).map(p=>[p.x,p.y])));
    const points=[...map.obstacles,...map.hazards,...Object.values(map.structures)];
    const players=[engine.controller(map,{x:-3,y:2}),engine.controller(map,{x:3,y:-2})];
    for(const player of players){
      points.push(player.pos());
      for(let step=0;step<60;step++)points.push(player.step(-1,1,.1));
    }
    for(let i=0;i<9;i++)points.push(world.stationPoint(plan.layoutStyle,map,9,i));
    if(config.archetype==='sorter'){
      config.environment={fixtures:{nodes:{...plan.nodes,emit:{role:'emitter',x:-3,y:5}}}};
      const round=require('../Signal-Sorter/source/game').createRound(config,3);
      points.push(...Object.values(round.state.points).map(([x,y])=>({x,y})));
    }
    for(const [width,height] of [[400,230],[560,245],[390,740],[1920,1080]]){
      const bounds=world.getDeckBounds(width,height,{...world.environment(config),layoutStyle:plan.layoutStyle});
      const plane=world.playPlane(bounds);
      for(const p of points){
        const x=plane.x+p.x*plane.width,y=plane.y+p.y*plane.height;
        assert.ok(x-24>=bounds.x && x+24<=bounds.x+bounds.width,dir+' horizontal footprint');
        assert.ok(y-43>=bounds.y && y+8<=bounds.y+bounds.height,dir+' vertical footprint');
      }
    }
  }
  assert.equal(layouts.size,7);
});

test('layout styles change the baked frame and backdrop depth even with the same palette and surface',()=>{
  const frames=new Set(),skies=new Set();
  for(const {layoutStyle} of Object.values(require('../floor_plans.json'))){
    const layers=[];
    world.createRenderer(960,540,{layoutStyle,sceneType:'noir_street',surfacePattern:'planks'},()=>{
      const layer=canvas();layers.push(layer);return layer;
    });
    skies.add(layers[0].signature());frames.add(layers[1].signature());
  }
  assert.equal(frames.size,7);
  assert.ok(skies.size>=5);
});

test('research and relay skies differ with identical scene, deck layout and palette',()=>{
  function sky(archetype){
    const env=world.environment({archetype,environment:{layoutStyle:'field',sceneType:'space_observatory'}});
    const layers=[];
    world.createRenderer(560,300,env,()=>{const layer=canvas();layers.push(layer);return layer;});
    return layers[0].signature();
  }
  assert.notEqual(sky('classifier'),sky('sorter'));
});
