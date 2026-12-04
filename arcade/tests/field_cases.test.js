const test=require('node:test');
const assert=require('node:assert/strict');
const {createFieldTest}=require('../field_cases');
require('../Feature-Classifier/source/game_logic');
const {createRound}=require('../Feature-Classifier/source/game');
const config=require('../Feature-Classifier/source/default.json');

test('one submission evaluates one case and exactly three successes unlock the level',()=>{
  for(const correct of [0,2,3,4]){
    let evaluations=0;
    const field=createFieldTest([1,2,3,4],number=>{evaluations++;return {correct:number<=correct,text:'prediction'};});
    for(let i=1;i<=4;i++){
      assert.equal(field.view().submit,'Test Case '+i+'/4');
      assert.equal(field.view().success,false);assert.equal(evaluations,i-1);
      field.step();
    }
    field.step();
    assert.equal(evaluations,4);
    assert.equal(field.view().done,true);
    assert.equal(field.view().accuracy,25*correct);
    assert.equal(field.view().success,correct>=3);
  }
});

test('counter-examples reward causal training; a failed shortcut model allows one audit',()=>{
  for(const role of ['true','spurious']){
    const round=createRound(config);
    let aligned=0,inverted=0;
    for(let i=0;i<6;i++){
      const actor=round.view().actors[1];
      if(actor.badge===actor.aura)aligned++;else inverted++;
      round.act(actor.aura);
    }
    assert.deepEqual([aligned,inverted],[4,2]);
    assert.ok(round.view().spuriousReliance>=60);
    const key=config.mechanics.features.find(f=>f.role===role).name;
    round.toggleFeature(key);assert.equal(round.view().completed,0);
    for(let i=0;i<4;i++)round.submit();
    assert.equal(round.view().success,false);assert.equal(round.view().auditAvailable,true);
    round.toggleFeature(key);
    round.validateAudit();
    if(role==='spurious'){
      for(let i=0;i<4;i++)round.submit();
      assert.equal(round.view().accuracy,100);assert.equal(round.view().stars,2);
      assert.equal(round.view().success,true);
    }else{
      round.validateAudit();
      assert.equal(round.view().done,true);assert.equal(round.view().success,false);
      assert.match(round.view().note,/reliable class signal/);
    }
  }
});

test('each decision game locks its controls and scores four domain-specific cases',()=>{
  const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
  for(const game of ['Alert-Dial','Claim-Inspector','Neighborhood-Vote','Reward-Workshop','Search-Desk']){
    const dir=path.resolve(__dirname,'..',game,'source'),config=require(dir+'/default.json');
    const ctx=vm.createContext({config});
    for(const file of ['../../shuffle.js','game_logic.js','../../field_cases.js','game.js']){
      vm.runInContext(fs.readFileSync(path.join(dir,file),'utf8'),ctx);
    }
    const r=vm.runInContext('withFieldTest(createRound(config))',ctx);
    const {mechanics:m,theme:t}=config;
    const select=label=>r.act(r.view().actions.indexOf(label));
    if(game==='Claim-Inspector'){
      for(const _ of m.answers){r.inspect();r.act(m.answers[t.claims.indexOf(r.view().subject)]);r.submit();}
    }else if(game==='Alert-Dial'){
      for(let i=0;i<m.cutoffs.length&&!r.view().field;i++){r.tune(i);r.submit();}
    }else{
      if(game==='Reward-Workshop')select(m.weights[1].join(' / '));
      if(game==='Search-Desk')for(const i of m.order)select(t.options[i]);
      if(game==='Neighborhood-Vote')for(const i of [1,2,3])select(m.positions[i]+' · '+t.classLabels[m.classes[i]]);
      r.submit();
    }
    for(let i=1;i<=4;i++){
      assert.equal(r.view().submit,'Test Case '+i+'/4',game);
      r.act(1);assert.equal(r.view().completed,i-1);
      assert.equal(r.view().done,false);r.submit();
      assert.match(r.view().note,new RegExp('Case '+i+'/4'));
    }
    assert.equal(r.view().done,true,game);
    assert.equal(r.view().success,r.view().accuracy>=75,game);
    assert.equal(r.view().auditAvailable,false);
  }
});

test('live split weights respond to causal and shortcut labels before the field test',()=>{
  for(const [role,key] of [['true','badge'],['spurious','aura']]){
    const round=createRound(config),values=()=>round.view().weights;
    assert.ok(values().every(w=>w.value===0));
    for(let i=0;i<6;i++)round.act(round.view().actors[1][key]);
    assert.equal(values().find(w=>w.role===role).value,100);
    assert.equal(values().find(w=>w.role===(role==='true'?'spurious':'true')).value,67);
    const before=round.view().prediction;
    assert.ok(before.confidence>50 && before.confidence<100);
    round.submit();
    const verified=round.view().verification[0];
    assert.equal(verified.side,before.side);
    assert.equal(verified.correct,round.view().verdict.correct);
  }
});

test('accurate training and field curveballs earn bonuses only once',()=>{
  const round=createRound(config);
  for(let i=0;i<6;i++)round.act(round.view().actors[1].badge);
  assert.equal(round.view().bonusPoints,50);
  assert.equal(round.view().points,110);
  for(let i=0;i<5;i++)round.submit();
  assert.equal(round.view().bonusPoints,100);
  assert.equal(round.view().points,240);
  assert.equal(round.view().stars,3);
});

test('best stars and scores survive reload independently per level and game',()=>{
  const vm=require('node:vm'),fs=require('node:fs');
  const script=fs.readFileSync(require.resolve('../tutorial.js'),'utf8')+';ArcadeProgress';
  const records=new Map(),localStorage={getItem:k=>records.get(k),setItem:(k,v)=>records.set(k,v)};
  for(const storage of [localStorage,undefined]){
    let progress=vm.runInNewContext(script,{localStorage:storage});
    progress.record('orchard',1,2,110);
    progress.record('orchard',1,1,150);
    progress.record('orchard',2,1,60);
    if(storage)progress=vm.runInNewContext(script,{localStorage:storage});
    assert.deepEqual(JSON.parse(JSON.stringify(progress.read('orchard'))),{1:{stars:2,score:150},2:{stars:1,score:60}});
    assert.equal(progress.unlocked(progress.read('orchard')),3);
    assert.equal(progress.unlocked(progress.read('reef')),1);
  }
});

test('a shortcut that verifies three of four field cases earns one star',()=>{
  const level=structuredClone(config);
  level.mechanics.curveballs=['green','green','red','red'].map((aura,i)=>({
    id:'case-'+i,item:{aura,core:i<3?'round':'spiky'}
  }));
  const round=createRound(level);
  for(let i=0;i<6;i++)round.act(round.view().actors[1].aura);
  for(let i=0;i<4;i++)round.submit();
  assert.equal(round.view().accuracy,75);
  assert.equal(round.view().stars,1);
});

test('shared value IDs retain their feature-specific meanings in each classifier column',()=>{
  const {classifierPresentation}=require('../Feature-Classifier/source/game');
  const original=structuredClone(config);
  const [shortcut,core]=original.mechanics.features;
  shortcut.values=[...core.values];
  original.theme.trueFeature={name:'Seal',values:['Deep Cut','Light Cut']};
  original.theme.spuriousFeatures=[{name:'Seal',values:['Gold Foil','Silver Foil']}];
  const ready=classifierPresentation(original),view=createRound(ready).view();
  const columns=new Map(view.traits);
  assert.equal(columns.size,2);
  assert.ok(['Deep Cut','Light Cut'].includes(columns.get('Seal (true)')));
  assert.ok(['Gold Foil','Silver Foil'].includes(columns.get('Seal (spurious)')));
  assert.match(ready.titleScreen.tagline,/Seal \(true\)/);
  assert.match(ready.titleScreen.tagline,/Seal \(spurious\)/);
});
