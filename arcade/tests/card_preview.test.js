const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const sprites = require('../procedural_sprites');
const plans = require('../floor_plans.json');
const {conduitWave} = require('../Signal-Sorter/source/game_logic');

// Record foreground pixels in viewport coordinates, after both camera and sprite transforms.
function preview(data, width, height, tier) {
  const hardware = [];
  let drawing;
  function canvas() {
    const stack = [];
    let transform = [0, 0, 1, 1];
    function vertex(x, y) {
      if (drawing) drawing.pixels.push([transform[0]+x*transform[2], transform[1]+y*transform[3]]);
    }
    const ctx = {
      save() { stack.push(transform.slice()); }, restore() { transform=stack.pop(); },
      scale(x,y) { transform[2]*=x; transform[3]*=y; },
      translate(x,y) { transform[0]+=x*transform[2]; transform[1]+=y*transform[3]; },
      fillRect(x,y,w,h) { vertex(x,y); vertex(x+w,y+h); }, moveTo:vertex, lineTo:vertex,
      createLinearGradient() { return {addColorStop(){}}; },
      fill(){}, clip(){}, stroke(){}, beginPath(){}, drawImage(){}
    };
    return {width, height, getContext:()=>ctx};
  }
  const observed = {...sprites};
  for (const method of ['drawChoice','drawHandlerAvatar','drawScannerPad','drawConduit','drawTerminalConsole',
    'drawEmitterTower','drawSwitchPad','drawFilterNode','drawGroundSink']) {
    observed[method] = (...args) => {
      drawing={method,options:args.at(-1),pixels:[]};
      hardware.push(drawing);
      sprites[method](...args);
      drawing=null;
    };
  }
  const env = vm.createContext({ProceduralSprites:observed, conduitWave,
    document:{createElement:canvas}, canvas:canvas(), data, plan:plans[data.archetype], tier});
  for (const file of ['procedural_world.js','signal_board.js','card_preview.js'])
    vm.runInContext(fs.readFileSync(path.join(__dirname,'..',file),'utf8'),env);
  vm.runInContext('cardPreview(canvas,data,plan,tier)()',env);
  for (const {method,pixels} of hardware) {
    assert.ok(pixels.length>1, method+' drew foreground pixels');
    assert.ok(pixels.every(([x,y])=>x>=0 && x<=width && y>=0 && y<=height), method+' fits the visible canvas');
  }
  return hardware;
}

test('card and wide header frame the classifier handler, both custom specimens and all three stations',()=>{
  const config=structuredClone(require('../Feature-Classifier/source/default.json'));
  config.titleScreen={artStyle:'noir_brass'};
  config.environment={sceneType:'noir_street',entities:[{silhouette:'vessel'},{silhouette:'spire'}]};
  config.world_physics.structures.checkpoint.style={shape:'round',visualStyle:'striped'};
  for(const [width,height] of [[640,320],[960,344]]){
    const frame=preview(config,width,height,1);
    const by=name=>frame.filter(f=>f.method===name).map(f=>f.options);
    assert.deepEqual(by('drawChoice').map(s=>s.entity.silhouette),['vessel','spire']);
    assert.equal(by('drawScannerPad')[0].shape,'round');
    assert.equal(sprites.avatarStyle(by('drawHandlerAvatar')[0]),'detective');
  }
});

test('sorter dioramas draw both live core displays, ground, switchgear and routed tracks inside the frame',()=>{
  const config=structuredClone(require('../Signal-Sorter/source/level3.json'));
  config.environment={sceneType:'conservatory',fixtures:structuredClone(plans.sorter)};
  config.environment.fixtures.nodes.emit.visualStyle='striped';
  for(const [width,height] of [[640,320],[960,344]]){
    const frame=preview(config,width,height,3);
    const by=name=>frame.filter(f=>f.method===name);
    const [tower]=by('drawEmitterTower');
    assert.equal(tower.options.visualStyle,'striped');
    const xs=tower.pixels.map(([x])=>x);
    assert.ok(Math.abs((Math.min(...xs)+Math.max(...xs))/2-width/2)<4);
    assert.deepEqual(by('drawTerminalConsole').map(f=>f.options.band),[0,1]);
    assert.equal(by('drawGroundSink').length,1);
    assert.equal(by('drawSwitchPad').length,3);
    assert.equal(by('drawFilterNode').length,2);
    assert.ok(by('drawConduit').some(f=>f.options.active));
  }
});
