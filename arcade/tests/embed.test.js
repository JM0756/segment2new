const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
class Element {
  children=[];
  classList={add(){},remove(){},toggle(){}};
  style={setProperty(){}};
  get childElementCount(){return this.children.length;}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;}
  getContext(){return this.context;}
  clientWidth=560;clientHeight=245;
  toDataURL(){return "data:image/png;base64,";}
  attrs={};
  setAttribute(k,v){this.attrs[k]=v;}
  getAttribute(k){return this.attrs[k];}
  focus(){}
  showModal(){this.open=true;}
  close(){this.open=false;}
}
const base=require('node:path').resolve(__dirname,'..');
for(const dir of fs.readdirSync(base).filter(name=>fs.existsSync(base+'/'+name+'/source/game.js'))){
  const path=base+'/'+dir+'/source/';
  const generatedPath = '../../../generated/'+dir+'/test_L1.json';
  for (const configPath of ['default.json', generatedPath]) {
    test(dir+' startup and host message with '+configPath,async ()=>{
      const elements=new Map();
      const imageURLs=[], drawings=new Set();
      const drawing = {
        clip(){}, clearRect(){},createLinearGradient(){return {addColorStop(){}};},roundRect(){},setTransform(){},save(){},restore(){},strokeRect(){},strokeText(){},rotate(){},scale(){},stroke(){},moveTo(){},lineTo(){},translate(){},ellipse(){},fillText(label){drawings.add(label);},
        measureText(text){return {width:text.length*5};},
        beginPath(){}, arc(){drawings.add('circle');}, fill(){},
        fillRect(){drawings.add(this.fillStyle);},
        drawImage(image,...bounds){assert.ok(bounds.every(Number.isFinite)); drawings.add('image');}
      };
      class Image {
        set src(url) {
          imageURLs.push(url);
          if (url.endsWith('missing.png')) return this.onerror();
          this.complete=true; this.width=this.naturalWidth=64; this.height=this.naturalHeight=32; this.onload();
        }
      }
      const events=[];
      const parent={postMessage:(message,origin)=>{assert.equal(origin,'https://host.example');events.push(message.event);}};
      const document={createElement:()=>Object.assign(new Element(),{context:drawing}),documentElement:{style:{setProperty(){}}},
        querySelector(key){if(!elements.has(key)) elements.set(key,new Element());return elements.get(key);}};
      let receive,keyDown,keyUp,fullscreenChange;
      document.addEventListener=(type,fn)=>{if(type==="fullscreenchange")fullscreenChange=fn;};
      const config=JSON.parse(fs.readFileSync(path+'default.json'));
      if (configPath !== 'default.json') {
        config.theme.backgroundImage='assets/scene.png';
        if(dir==='Feature-Classifier'){
          config.environment={platform:{material:'wood_deck',borderStyle:'wood_trim',sceneryLayout:'panoramic',deckFill:'#345634',gridLine:'#284925',borderAccent:'#71a66c',bayLeftAccent:'#81ab64',bayRightAccent:'#bc8643'},weather:{type:'dust',intensity:.4,angle:12,tint:'#bb9966'},particles:{type:'sun_rays',density:.3,tint:'#ffcc77'}};
          config.world_physics.structures.leftTarget.x=.42;
          config.world_physics.structures.rightTarget.x=.58;
          config.titleScreen={catchyTitle:'Orchard Watch',divisionBadge:'FIELD UNIT',tagline:'Trace the reliable stem.',fontStyle:'storybook_bold',artStyle:'botanical_parchment'};
          Object.assign(config.theme,{title:'Orchard',class0:{name:'Apple'},class1:{name:'Pear'},
            trueFeature:{name:'Stem',values:['Forked','Single']},spuriousFeatures:[{name:'Paint',values:['Ochre','Indigo']}]});
        }
        if(dir==='Claim-Inspector'){
          config.theme.sprites={class0_asset:'assets/first.png',class1_asset:'assets/missing.png'};
        }else{
          config.theme.class0Sprite='assets/first.png';config.theme.class1Sprite='assets/missing.png';
        }
      }
      const search = configPath === 'default.json' ? '' : '?config='+encodeURIComponent(configPath)+'&level=2';
      let requested;
      const elementIds=new Set(Array.from(fs.readFileSync(path+'index.html','utf8').matchAll(/\bid="([^"]+)"/g),match=>match[1]));
      document.getElementById=key=>{if(!elementIds.has(key))return null;const el=document.querySelector(key);el.context=drawing;return el;};
      let frame;
      const context=vm.createContext({location:{search,origin:"http://localhost"},performance,requestAnimationFrame(fn){frame=fn;},document,parent,URLSearchParams,URL,Image,setTimeout,clearTimeout,
        window:{devicePixelRatio:2,location:{search,href:'http://localhost/arcade/'+dir+'/source/index.html'+search},addEventListener:(type,fn)=>{if(type==='message')receive=fn;if(type==='keydown')keyDown=fn;if(type==='keyup')keyUp=fn;}},
        fetch:async url=>{if(url==='../../floor_plans.json')return {json:async()=>require('../floor_plans.json')};requested=url;return {json:async ()=>config};}});

      const scripts=fs.readFileSync(path+'index.html','utf8').matchAll(/<script src="([^"]+)"/g);
      for(const [,file] of scripts) vm.runInContext(fs.readFileSync(path+file,'utf8'),context);
      await new Promise(resolve=>setImmediate(resolve));
      assert.equal(requested,configPath);
      assert.equal(elements.get('title').textContent,config.theme.title+(dir==='Signal-Sorter'?' · Stage '+(configPath==='default.json'?1:2):''));
      if (configPath === 'default.json') {
        assert.deepEqual(imageURLs,[]);

      } else {
        const assets='http://localhost/generated/'+dir+'/assets/';
        assert.deepEqual(imageURLs,[assets+'first.png',assets+'missing.png']);
      }

      receive({source:parent,origin:'https://host.example',data:{type:'LOAD_CONFIG',config}});
      await new Promise(resolve=>setImmediate(resolve));
      const arena=elements.get('arena');arena.width=560;arena.height=144;arena.context=drawing;
      const primitiveCalls=new Set();
      const fixtureRoles=new Set();
      context.recordPrimitive=(name,options)=>{
        primitiveCalls.add(name);
        if(name==='drawChoice')fixtureRoles.add(options.role);
        if(name==='drawControlStation')fixtureRoles.add(options.kind);
      };
      vm.runInContext(`for(const name of Object.keys(ProceduralSprites)){
        const draw=ProceduralSprites[name];if(typeof draw!=="function")continue;ProceduralSprites[name]=(...args)=>{recordPrimitive(name,args[3]);return draw(...args)};
      }`,context);
      frame(performance.now());
      assert.equal(drawing.imageSmoothingEnabled,false);
      assert.ok(vm.runInContext('sceneRenderer && deck.width<worldWidth && deck.y>0',context));
      assert.ok(drawings.has('image')); // The baked panorama and deck were composited.
      for(const name of ['drawEmitterTower','drawTerminalConsole','drawConduit'])
        assert.equal(primitiveCalls.has(name),dir==='Signal-Sorter',dir+' fixture '+name);
      assert.equal(primitiveCalls.has('drawChoice'),dir!=='Signal-Sorter');
      assert.ok(primitiveCalls.has('drawWorldLabel'));
      const plan=require('../floor_plans.json')[config.archetype];
      const expectedRoles=[plan.choice,plan.checkpoint].filter(role=>role && role!=='scanner');
      assert.deepEqual(fixtureRoles,new Set(expectedRoles));
      const centerSprite=dir==='Signal-Sorter'?'drawSwitchPad':dir==='Feature-Classifier'?'drawScannerPad':'drawControlStation';
      assert.ok(primitiveCalls.has(centerSprite),dir+' rendered '+centerSprite);
      if(configPath==='default.json'){
        await vm.runInContext('const declaredConfig=config;start({...config,environment:{...config.environment,fixtures:{}}},configPath)',context);
        primitiveCalls.clear();
        frame(performance.now());
        for(const fixture of ['drawEmitterTower','drawTerminalConsole','drawConduit','drawChoice','drawControlStation','drawScannerPad'])
          assert.ok(!primitiveCalls.has(fixture),dir+' rendered an undeclared '+fixture);
        await vm.runInContext('start(declaredConfig,configPath)',context);
        frame(performance.now());
      }
      assert.equal(arena.width,1120);assert.equal(arena.height,490);
      if(dir==='Feature-Classifier'){
        for(const [width,height,scale] of [[800,450,450/620],[1920,1080,1.25],[390,740,.68]]){
          arena.clientWidth=width;arena.clientHeight=height;frame(performance.now());
          const layout=vm.runInContext('layout',context);
          assert.equal(layout.uiScale,scale);
          const pads=vm.runInContext('[world.structures.leftTarget,world.structures.checkpoint,world.structures.rightTarget]',context);
          assert.deepEqual(Array.from(pads,p=>[p.x,p.y]),[plan.anchors.leftTarget,plan.anchors.checkpoint,plan.anchors.rightTarget]);
          assert.ok(pads[1].x-pads[0].x>=.35 && pads[2].x-pads[1].x>=.35);
          assert.equal(vm.runInContext('Math.round((mapWidth()+2*deck.x)*layout.uiScale)',context),width);
          assert.equal(vm.runInContext('worldWidth*layout.uiScale',context),width);
          assert.equal(arena.width,width*2); // DPR changes resolution independently of layout.
        }
      }
      const read=code=>vm.runInContext(code,context);
      const press=(key,code=key)=>keyDown({key,code,preventDefault(){},target:{matches:()=>false}});
      function checkFullscreenPause(){
        document.fullscreenElement=arena;fullscreenChange();
        press('P');assert.ok(read('pauseMenu.open'));press('p');
        document.fullscreenElement=null;fullscreenChange();assert.ok(read('pauseMenu.open'));
        receive({source:parent,origin:'http://localhost',data:{type:'ARCADE_FULLSCREEN_EXIT',run:null}});
        assert.ok(read('pauseMenu.open'));press('p');
        assert.equal(read('pauseMenu.open'),false);
      }
      if(dir==='Signal-Sorter'){
        assert.equal(read('startScreen.hidden'),false);
        read('startScreen.children[0].children[4].onclick()');
        checkFullscreenPause();
        const time=performance.now();frame(time+50);
        read("config.theme.lowLabel='Low Sine';config.theme.highLabel='High Twin'");
        frame(time+60);
        const next=elements.get('next0').textContent;
        assert.match(next,/^NEXT 1 · (?:LOW \/ SINE|HIGH \/ TWIN)(?: \+ STATIC)? · [\d.]+s TO SWITCH$/);
        const controls=elements.get('detail').children.map(p=>p.textContent);
        assert.equal(controls[0],'A: LEFT');assert.ok(controls.includes('FLT: OFF'));
        if(read('tier')>=2)assert.ok(controls.includes('B: PASS') && controls.includes('C: RIGHT'));
        const elapsed=read('round.state.time');
        press('Escape');frame(time+5000);assert.equal(read('round.state.time'),elapsed);
        assert.ok(read('pauseMenu.open'));press('Escape');assert.equal(read('pauseMenu.open'),false);
        frame(time+5100);assert.ok(read('round.state.time')>elapsed);
        for(const win of [false,true]){
          read('Object.assign(round.state,{done:true,stars:'+Number(win)+'});render()');
          assert.match(read('cleared.children[0].textContent'),win?/CLEARED/:/OVERLOAD/);
          const [,summary,primary,card]=read('cleared.children');
          assert.ok(summary.textContent);assert.equal(primary.className,'next-stage');
          assert.equal(primary.textContent,win?'NEXT LEVEL':'RETRY STAGE');
          assert.equal(card.className,'stage-card');assert.match(card.children[1].textContent,/SNR/);
          assert.equal(card.children[0].textContent,win?'★☆☆':'☆☆☆');
        }
        return;
      }
      if(config.titleScreen){
        const intro=read('startScreen'),panel=intro.children[0];
        assert.equal(intro.hidden,false);
        assert.match(intro.className,/storybook_bold botanical_parchment/);
        assert.equal(panel.children[1].textContent,'Orchard Watch');
        assert.equal(panel.children[3].children.length,3);
        assert.match(panel.children[3].children[0].textContent,/☆☆☆ · Best Score 0/);
        assert.equal(panel.children[4].textContent,'START');
        assert.equal(panel.children[5].textContent,'HOW TO PLAY');
        press('d');assert.equal(read('held.size'),0);
        panel.children[5].onclick();
        assert.equal(intro.hidden,true);assert.equal(read('guideStep'),0);
        read("ArcadeProgress.record(gameId,1,2,85);showStartScreen(config.titleScreen)");
        assert.match(intro.children[0].children[3].children[0].textContent,/★★☆ · Best Score 85/);
        intro.children[0].children[4].onclick();assert.equal(intro.hidden,true);
      }else if(dir==='Feature-Classifier'){
        const intro=read('startScreen');
        assert.equal(intro.hidden,false);
        assert.equal(intro.children[0].children[1].textContent,config.theme.title);
        assert.equal(read('config.environment.platform.material'),'lab_tile');
        assert.ok(read('sceneRenderer && deck.x>0 && deck.width<worldWidth'));
        assert.equal(read('config.environment.weather.type'),'dust');
        assert.equal(read('config.environment.particles.type'),'neon_glints');
        for(const [label,weather,particles,style] of [['Reef','bubbles','spores','abyssal_neon'],
          ['Detective','rain','sun_rays','noir_brass'],['Summit','snow','clouds','alpine_console']]){
          context.classLabel=label;
          const inferred=read("classifierPresentation({...config,environment:undefined,titleScreen:undefined,theme:{...config.theme,title:'Signal Watch',options:[classLabel,'Other']}})");
          assert.equal(inferred.environment.weather.type,weather);
          assert.equal(inferred.environment.particles.type,particles);
          assert.equal(inferred.titleScreen.artStyle,style);
        }
        intro.children[0].children[4].onclick();
      }else assert.equal(read('startScreen.hidden'),true);
      if(dir==='Feature-Classifier')checkFullscreenPause();
      press('Escape');
      assert.ok(read('pauseMenu.open'));
      assert.deepEqual(Array.from(read('pauseMenu.children.slice(2)'),b=>b.textContent),
        ['RESUME','SFX: OFF','MUSIC: OFF','TRY LEVEL AGAIN','HOW TO PLAY','QUIT TO MENU']);
      press('Escape');
      assert.equal(read('pauseMenu.open'),false);
      const actions=elements.get('actions');
      assert.ok(actions.children.every(b=>!/^\[[12]\]/.test(b.textContent)));
      assert.match(actions.children[0].textContent,/Move/);
      const instruction=()=>elements.get('instruction').textContent;
      const markup=fs.readFileSync(path+'index.html','utf8');
      assert.match(markup,/<\/header><\/section>\s*<section class="console"/);
      for(const id of ['phase','objective','itemId','traits','progress','pips','actions','help'])
        assert.ok(markup.split('<section class="console"')[1].includes('id="'+id+'"'));
      assert.ok(drawings.has(read('view.checkpointLabel')));
      for(const prefix of ['01 · ','02 · '])assert.ok([...drawings].some(label=>typeof label==='string' && label.startsWith(prefix)));
      const initialScore=read('JSON.stringify(view.score)');
      assert.match(instruction(),/Part 1 · 1\/6/);
      if(configPath!== 'default.json'){
        elements.get('skip').onclick();
        await read('start(config,configPath)');
        assert.equal(read('guideStep'),-1);
        elements.get('help').onclick();
        frame(performance.now());
      }
      let now=performance.now();
      arena.getBoundingClientRect=()=>({left:0,top:0,width:arena.clientWidth,height:arena.clientHeight});
      const click=(x,y)=>arena.onclick({clientX:read('(deck?.x||0)*layout.uiScale')+x*read('mapWidth()*layout.uiScale'),
        clientY:read('floorTop()*layout.uiScale')+y*read('floorHeight()*layout.uiScale')});
      function tick(count){for(let n=0;n<count;n++){now+=30;frame(now);}}
      const center=read('world.structures.checkpoint');
      press('d');tick(3);keyUp({key:'d'});tick(8);
      assert.match(instruction(),/Part 1 · 2\/6/);
      click(center.x,center.y);tick(100);assert.match(instruction(),/Part 1 · 3\/6/);
      const clickLeader=side=>{
        const sign=read('signs()')[side];
        click(sign.x,sign.y);tick(100);
      };
      clickLeader(0);
      assert.match(instruction(),/Part 2 · 4\/6/);
      if(dir==='Feature-Classifier'&&configPath!== 'default.json'){
        const summary=read('config.titleScreen.tagline');
        assert.ok(instruction().includes(summary));
        for(const word of ['Apple','Pear','Forked','Single','Stem','Paint'])assert.ok(summary.includes(word));
        assert.deepEqual(Array.from(read('signs()'),s=>s.label),['Apple','Pear']);
        assert.ok(drawings.has('01 · Apple') && drawings.has('02 · Pear'));
        assert.deepEqual(Array.from(read('view.traits'),r=>r[0]).sort(),['Paint','Stem']);
      }
      elements.get('continue').onclick();assert.match(instruction(),/5\/6/);
      elements.get('continue').onclick();assert.match(instruction(),/6\/6/);
      elements.get('continue').onclick();assert.equal(elements.get('guide').hidden,true);
      assert.equal(read('JSON.stringify(view.score)'),initialScore);
      click(center.x,center.y);tick(100);
      const long='Pulsing translucent bell fringed with luminous silver tentacles';
      context.longTrait=long;
      read("const originalView=round.view.bind(round); round.view=()=>({...originalView(),traits:[['Anatomy',longTrait]]});render()");
      assert.ok(elements.get('traits').children.some(cell=>cell.children[1].textContent===long));
      frame(now+=30);assert.ok(!drawings.has(long));
      read('round.view=originalView;render()');
      frame(now+=30);
      if(dir!=='Feature-Classifier'){
        assert.equal(read('escortMode'),false);
        assert.equal(read('world.hazards.length'),0);
        assert.doesNotMatch(read("lines.join(' ')"),/tether|Feature-Classifier|Spurious Reliance/i);
        read("const choices=[];const act=round.act.bind(round);round.act=i=>{choices.push(i);return act(i)}");
        clickLeader(0);clickLeader(1);assert.deepEqual(Array.from(read('choices')),[0,1]);
        assert.equal(read("'specimen' in pilot"),false);
        if(dir==='Alert-Dial'){
          press(' ','Space');tick(45);
          assert.equal(read('view.calibration.evaluated'),true);
          assert.equal(read('feedback'),null);
          assert.equal(read('hits.length'),0);
        }
        return;
      }
      press('1');press('2');assert.ok(read('pilot.tethered'));
      // Exercise actual keyboard and canvas input against each game's round adapter.
      await read('start(config,configPath)');frame(now+=30);
      read("const decisions=[]; const act=round.act.bind(round); round.act=i=>{decisions.push(i);return act(i)}");
      const moveTo=(x,y)=>{read(`pilot.walkTo({x:${x},y:${y}})`);tick(140);};
      assert.equal(read('world.hazards.length'),0);
      moveTo(.03,.93);press('e');assert.deepEqual(Array.from(read('decisions')),[]);
      assert.equal(read('scanTime'),-Infinity);
      const emptyBay=read('signs()[0]');moveTo(emptyBay.x,emptyBay.y);press('e');
      assert.equal(read('decisions.length'),0);
      assert.deepEqual([read('pilot.specimen().x'),read('pilot.specimen().y')],[center.x,center.y]);

      const weightRows=elements.get('weights').children;
      assert.ok(weightRows.length>0);
      assert.ok(weightRows.every(row=>row.children[2].textContent==='0%'));
      for(const [side,key] of [[0,'e'],[1,'Space']]){
        moveTo(center.x,center.y);press(' ','Space');assert.ok(read('pilot.tethered'));
        press('e');assert.ok(read('pilot.traced'));
        assert.ok(elements.get('traits').children.some(cell=>cell.className==='scan-trace'));
        const target=read('signs()')[side];
        moveTo(target.x,target.y);
        assert.notEqual(read('pilot.specimen().x'),center.x);
        assert.notEqual(read('pilot.specimen().x'),read('pilot.pos().x'));
        press(key==='Space'?' ':key,key);
        assert.ok(read('decisions').includes(side));assert.equal(read('pilot.tethered'),false);
        assert.equal(read('view.training'),true);
        const state=read('view');
        state.weights.forEach(({key,name,value},i)=>{
          assert.ok(value>0);
          if(side===0)assert.equal(value,100);
          assert.equal(state.weightsByCue[key],value);
          assert.equal(state.weightsByCue[name],value);
          assert.equal(state.weightsByCue[name.toLowerCase()],value);
          assert.equal(weightRows[i].children[2].textContent,value+'%');
          assert.equal(weightRows[i].children[1].children[0].style.width,value+'%');
        });
      }
      const target=read('signs()')[0],before=read('decisions.length');
      moveTo(center.x,center.y);press('e');click(target.x,target.y);
      assert.equal(read('decisions.length'),before);tick(120);
      assert.equal(read('decisions.length'),before+1);
      await read('start(config,configPath)');frame(now+=30);
      assert.equal(read('guideStep'),-1);
      if(config.titleScreen){
        read('enteredTitle=null');await read('start(config,configPath)');
        assert.equal(read('startScreen.hidden'),false);
        read('startScreen.children[0].children[4].onclick()');
        assert.equal(read('startScreen.hidden'),true);assert.equal(read('guideStep'),-1);
      }
      elements.get('help').onclick();assert.equal(read('guideStep'),0);
      elements.get('skip').onclick();assert.equal(read('guideStep'),-1);
      if(dir==='Feature-Classifier'||dir==='Signal-Sorter'){
        const followShortcut=dir==='Feature-Classifier';
        for(let i=0;i<(dir==='Feature-Classifier'?6:config.mechanics.samples.length);i++){
          const side=dir==='Feature-Classifier'?read(followShortcut?'view.actors[1].aura':'view.actors[1].badge'):
            config.theme.options.indexOf(elements.get('subject').textContent);
          click(center.x,center.y);tick(100);clickLeader(side);
        }
        assert.ok(read('view.field'));
        press(' ','Space');tick(16);
        const side=read('flight.side'),hit=read('hits.find(h=>!h.station).x/mapWidth()');
        assert.ok(side?hit>center.x:hit<center.x);
        assert.ok(drawings.has(read("flight.name+' ('+flight.confidence+'%)'")));
        assert.equal(read('view.completed'),0);
        tick(20);assert.equal(read('view.completed'),1);
        assert.equal(read('flight.arrived'),true);
        assert.ok(drawings.has(read("flight.correct?'#60d99c':'#ff726c'")));
        tick(210);
        assert.equal(elements.get('pips').children.length,4);
        assert.deepEqual(elements.get('pips').children.map(p=>p.className),
          Array.from(read('view.verification'),r=>r.correct?'verified':'missed'));
        assert.ok(drawings.has('#ff726c'));
        assert.match(elements.get('verification').textContent,/FIELD TEST · 4\/4/);
        if(followShortcut){
          assert.ok(read('view.auditAvailable'));
          if(configPath!=='default.json'){
            elements.get('auditChoices').children.find(row=>row.children[0].textContent.startsWith('[CAUSAL]')).children[2].onclick();
            elements.get('auditActions').children[0].onclick();
            assert.equal(read('passed'),false);
            await actions.children.find(b=>b.textContent==='Replay').onclick();
            assert.equal(read('guideStep'),-1);
            assert.equal(read('view.phase'),'Training');
            elements.get('help').onclick();assert.equal(read('guideStep'),0);
            elements.get('skip').onclick();assert.equal(read('view.phase'),'Training');
            return;
          }
          assert.equal(elements.get('breakdown').children.length,4);
          const [header,classes]=elements.get('breakdown').children[0].children;
          assert.deepEqual(header.children.map(n=>n.textContent),['cb1','♦ Curveball','✗ Misclassified']);
          assert.equal(header.children[2].className,'case-missed');
          assert.match(classes.children[0].textContent,/^Predicted: /);
          assert.match(classes.children[1].textContent,/^Actual: /);
          assert.ok(elements.get('auditChoices').children.some(row=>row.children[1].className==='weight-spurious'));
          assert.match(fs.readFileSync(base+'/style.css','utf8'),/progress\.weight-spurious\{accent-color:#ff8179/);
          assert.match(elements.get('learnedRule').textContent,/score = .*Surface static.*score > 0/);
          const prune=elements.get('auditChoices').children.find(row=>row.children[0].textContent.startsWith('[SPURIOUS]')).children[2];
          assert.equal(prune.textContent,'PRUNE TO 0');
          prune.onclick();
          assert.match(elements.get('projection').textContent,/100%/);
          elements.get('auditActions').children[0].onclick();
          assert.match(elements.get('levelHub').children[0].textContent,/★★☆/);
          assert.equal(read('view.phase'),'Audit Win');
          const overlay=read('cleared');
          assert.equal(overlay.hidden,false);
          const [title,summary,next,card]=overlay.children;
          assert.equal(title.textContent,'STAGE 1 CLEARED!');
          assert.match(summary.textContent,/4\/4 Field Test Passed/);
          assert.equal(next.textContent,'NEXT LEVEL');
          assert.equal(card.children[0].textContent,'★★☆');
          assert.match(card.children[2].textContent,/Total Score .*curveball bonus/);
          assert.equal(card.children[3].textContent,'REPLAY STAGE FOR 3 STARS');
        }
        assert.equal(read('view.stars'),followShortcut?2:3);
        assert.ok(actions.children.some(b=>b.textContent==='Next Level →'));
      }
    });
  }
}

test('tutorial memory survives a fresh player and distinguishes saved games of the same genre',()=>{
  const storage=new Map();
  const player=()=>{
    const ctx=vm.createContext({URL,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)}});
    return vm.runInContext(fs.readFileSync(base+'/tutorial.js','utf8')+';ArcadeTutorial',ctx);
  };
  const first=player(),origin='http://localhost',slug='a'.repeat(32);
  const id=first.gameId('/generated/.tmp/session-one/Alert-Dial/'+slug+'/game_L1.json',origin);
  first.finish(id);
  const reload=player();
  assert.equal(reload.has(reload.gameId('/generated/Alert-Dial/'+slug+'/game_L3.json',origin)),true);
  assert.equal(reload.has(reload.gameId('/generated/Alert-Dial/other_L1.json',origin)),false);
  assert.equal(reload.gameId('level2.json',origin+'/arcade/Alert-Dial/source/index.html'),'Alert-Dial');
});
