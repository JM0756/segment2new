const test=require('node:test');
const assert=require('node:assert/strict');
const p=require('./progression.js');
test('first entry for any requested tier uses tutorial and hides AI',()=>{
  for(const request of [0,1,2]){
    const level=p.enter(0,request);
    assert.equal(level,0);
    assert.equal(p.canRemix(level,0),false);
  }
});
test('tutorial completion opens level one and enables remix only outside tutorial',()=>{
  const unlocked=p.complete(0,0,{passed:true,accuracy:50,stars:1});
  assert.equal(unlocked,1);
  assert.equal(p.enter(unlocked,2),1);
  assert.ok(p.canRemix(1,unlocked));
  assert.equal(p.canRemix(0,unlocked),false);
});
test('level two unlock requires a completed level one and at least 75 percent',()=>{
  assert.equal(p.complete(0,1,{passed:true,accuracy:100,stars:3}),0);
  assert.equal(p.complete(1,1,{passed:false,accuracy:90,stars:3}),1);
  assert.equal(p.complete(1,1,{passed:true,accuracy:74.9,stars:3}),1);
  assert.equal(p.complete(1,1,{passed:true,accuracy:75,stars:3}),2);
  assert.equal(p.complete(1,1,{passed:true,accuracy:75,stars:2}),2);
  assert.equal(p.enter(2,2),2);
});

async function mountStudio(){
  const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
  const records=new Map(),nodes=new Map(),listeners={};
  const intervals=new Map();
  function element(){return {
    value:'',dataset:{},classList:{add(){},remove(){},toggle(){}},focus(){},scrollIntoView(){},addEventListener(){},
    children:[],style:{setProperty(){}},contentWindow:{},removeAttribute(key){delete this[key];},
    getContext:()=>({createLinearGradient:()=>({addColorStop(){}}),clip(){},lineTo(){},moveTo(){},drawImage(){},fillRect(){},scale(){},ellipse(){},beginPath(){},fill(){},stroke(){},save(){},restore(){},translate(){}}),toDataURL:()=>'',matches:()=>false,setAttribute(){},
    append(...nodes){this.children.push(...nodes);},replaceChildren(...nodes){this.children=nodes;}
  };}
  const get=id=>{if(!nodes.has(id))nodes.set(id,element());return nodes.get(id);};
  const game='Feature-Classifier',levels={1:'/arcade/Feature-Classifier/source/default.json',2:'/arcade/Feature-Classifier/source/level2.json',3:'/arcade/Feature-Classifier/source/level3.json'};
  const item={game,title:'Orbital Station',levels};
  const context=vm.createContext({document:{addEventListener:(k,f)=>listeners[k]=f,documentElement:element(),body:element(),createElement:element,getElementById:get},
    location:{origin:'http://localhost:8000'},window:{matchMedia:()=>({matches:false}),addEventListener:(k,f)=>listeners[k]=f},
    localStorage:{getItem:k=>records.get(k),setItem:(k,v)=>records.set(k,v)},
    fetch:async url=>({ok:true,json:async()=>String(url).startsWith('/arcade/')?JSON.parse(fs.readFileSync(path.join(__dirname,'..',url))):({items:[item],health:{model:'auto'}})}),
    setTimeout(fn,ms){intervals.set(ms,fn);return ms;},clearTimeout(ms){intervals.delete(ms);},Option:class{},URL,URLSearchParams,crypto:require('node:crypto'),setInterval(fn,ms){intervals.set(ms,fn);return ms;},clearInterval(ms){intervals.delete(ms);}});
  for(const file of ['../arcade/tutorial.js','../arcade/environment.js','../arcade/procedural_world.js','../arcade/procedural_sprites.js','../arcade/Signal-Sorter/source/game_logic.js','../arcade/signal_board.js','../arcade/card_preview.js','progression.js','app.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,file),'utf8'),context);
  await new Promise(resolve=>setImmediate(resolve));
  return {get,context,intervals,listeners,game,levels,records,item};
}

test('Studio mounts the default tutorial first and gates the floating remix control',async()=>{
  const {get,listeners,game,levels,records,intervals}=await mountStudio();
  get('catalog').children[0].onclick();
  const stage=get('stage');
  assert.equal(stage.src.searchParams.get('mode'),'tutorial');
  assert.equal(stage.src.searchParams.get('config'),levels[1]);
  assert.equal(get('remixToggle').hidden,true);
  assert.equal(get('stageChat').hidden,true);
  function message(type,passed=true,accuracy=100,stars=accuracy>=75?3:2){
    listeners.message({origin:'http://localhost:8000',source:stage.contentWindow,data:{
      type,archetype:game,level:Number(stage.src.searchParams.get('level')),
      run:stage.src.searchParams.get('run'),accuracy,stars,passed}});
  }
  message('ARCADE_NEXT');assert.equal(stage.src.searchParams.get('level'),'0');
  message('ARCADE_PROGRESS');assert.equal(stage.src.searchParams.get('level'),'0');
  message('ARCADE_NEXT');assert.equal(stage.src.searchParams.get('level'),'1');
  get('remixToggle').onclick();assert.equal(get('stageChat').hidden,false);
  listeners.fullscreenchange();assert.equal(get('stageChat').hidden,true);
  get('remixToggle').onclick();assert.equal(get('stageChat').hidden,false);
  listeners.fullscreenchange();assert.equal(get('stageChat').hidden,true);
  message('ARCADE_PROGRESS',false,60);message('ARCADE_NEXT');
  assert.equal(stage.src.searchParams.get('level'),'1');
  for(const next of [2,3]){
    message('ARCADE_PROGRESS',true,100,next===2?2:3);message('ARCADE_NEXT');
    assert.equal(stage.src.searchParams.get('config'),levels[next]);
    assert.equal(get('stageChat').hidden,true);
  }
  assert.equal(records.has('arcade-progress-v1/'+game),false);
  get('saveProgress').onclick();assert.equal(get('saveProgress').title,'Progress saved');
  assert.equal(get('saveProgress').dataset.saved,'true');intervals.get(1500)();
  assert.equal(get('saveProgress').title,'Save progress');assert.equal(get('saveProgress').dataset.saved,undefined);
  assert.equal(Number(records.get('arcade-progress-v1/'+game)),3);
  get('catalog').children[0].onclick();assert.equal(stage.src.searchParams.get('level'),'1');
  assert.equal(records.get('arcade_tutorial_completed:'+game),'1');
});

test('plain Enter sends and modified or composing Enter leaves the text alone',async()=>{
  const {get}=await mountStudio();
  let sent=0,prevented=0;
  get('composer').requestSubmit=()=>sent++;
  for(const flags of [{shiftKey:true},{ctrlKey:true},{metaKey:true},{isComposing:true},{}]){
    get('theme').onkeydown({key:'Enter',preventDefault:()=>prevented++,...flags});
  }
  assert.deepEqual([sent,prevented],[1,1]);
});

test('fresh prompts create procedural games until the user explicitly chooses revision or raster art',async()=>{
  const {get,context,item,game,levels}=await mountStudio();
  const html=require('node:fs').readFileSync(require('node:path').join(__dirname,'index.html'),'utf8');
  assert.doesNotMatch(html.match(/<input id="sprites"[^>]*>/)[0],/\bchecked\b/);
  assert.equal(get('reviseGame').disabled,true);
  assert.equal(get('theme').placeholder,'Describe a new game to generate...');
  assert.equal(get('sprites').checked,false);

  item.thumbnail='assets/class0.png';
  get('catalog').children[0].onclick();
  assert.equal(get('reviseGame').disabled,false);
  assert.equal(get('game').disabled,false);
  const posts=[];
  context.fetch=async (url,options)=>{
    if(options?.method==='POST'){
      posts.push([url,JSON.parse(options.body)]);
      return {ok:true,json:async()=>({ok:true,config_path:levels[1],levels,config:{theme:{title:'Result'}}})};
    }
    return {ok:true,json:async()=>({items:[item],health:{model:'auto'}})};
  };
  async function submit(text){
    get('theme').value=text;
    await get('composer').onsubmit({preventDefault(){}});
    return posts.at(-1);
  }
  get('game').value='Alert-Dial';
  let [url,body]=await submit('Make a tide game');
  assert.equal(url,'/api/generate');
  assert.equal(body.game,'Alert-Dial');assert.equal(body.sprites,false);assert.equal(body.path,undefined);

  get('reviseGame').onclick();assert.equal(get('game').disabled,true);
  get('sprites').checked=true;
  [url,body]=await submit('Change the colors');
  assert.equal(url,'/api/chat-refine');assert.equal(body.path,levels[1]);assert.equal(body.sprites,true);
  assert.equal(get('sprites').checked,false);
  assert.equal((await submit('Build something new'))[0],'/api/generate');

  get('reviseGame').onclick();get('newGame').onclick();
  assert.equal(get('game').disabled,false);
  get('remixText').value='Edit from the arena';
  await get('stageChat').onsubmit({preventDefault(){}});
  assert.equal(posts.at(-1)[0],'/api/chat-refine');
  get('back').onclick();
  assert.equal(get('reviseGame').disabled,true);assert.equal(get('sprites').checked,false);
  assert.equal(get('theme').placeholder,'Describe a new game to generate...');
});

test('submitting immediately replaces the hub with a user turn and cycling assistant status',async()=>{
  const {get,context,intervals,item}=await mountStudio();
  let finish;
  context.fetch=async url=>{
    if(url==='/api/generate')return new Promise(resolve=>finish=resolve);
    return {ok:true,json:async()=>({items:[item],health:{model:'auto'}})};
  };
  get('theme').value='Run a space station';
  const request=get('composer').onsubmit({preventDefault(){}});
  assert.equal(get('home').hidden,true);assert.equal(get('thread').hidden,false);
  assert.equal(get('thread').children[0].textContent,'Run a space station');
  const bubble=get('thread').children[1].children[0];
  assert.equal(bubble.textContent,'Thinking…');intervals.get(1600)();
  assert.equal(bubble.textContent,'Designing world…');
  assert.equal(get('theme').value,'');
  finish({ok:true,json:async()=>({ok:true,config_path:item.levels[1],config:{theme:{setting:'Station'}},summary:'Welcome aboard.'})});
  await request;
  assert.equal(intervals.has(1600),false);
  assert.equal(get('thread').children[1].children[0].textContent,'Welcome aboard.');
  assert.equal(get('play').hidden,false);
});

test('theme selection and Alt+T cycle and persist the three themes',async()=>{
  const {get,context,listeners,records}=await mountStudio();
  const doc=context.document.documentElement;
  assert.equal(doc.dataset.theme,'dark');
  for(const mode of ['light','invert','dark']){
    listeners.keydown({target:get('mode-dark'),key:'t',altKey:true,preventDefault(){}});
    assert.equal(doc.dataset.theme,mode);assert.equal(records.get('studio-theme'),mode);
  }
  get('mode-invert').onclick();assert.equal(doc.dataset.theme,'invert');
});

test('Studio text tokens meet 4.5:1 against all three surfaces in each theme',()=>{
  const css=require('node:fs').readFileSync(require('node:path').join(__dirname,'style.css'),'utf8');
  function luminance(hex){
    let rgb=hex.slice(1);
    if(rgb.length===3)rgb=[...rgb].map(x=>x+x).join('');
    const values=rgb.match(/../g).map(x=>parseInt(x,16)/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
    return values[0]*.2126+values[1]*.7152+values[2]*.0722;
  }
  function ratio(a,b){
    const [lo,hi]=[luminance(a),luminance(b)].sort((x,y)=>x-y);
    return (hi+.05)/(lo+.05);
  }
  for(const selector of [':root{',':root[data-theme=light]{',':root[data-theme=invert]{']){
    const rule=css.split(selector)[1].split('}')[0];
    const color=Object.fromEntries([...rule.matchAll(/--([\w-]+):(#[a-f0-9]+)/gi)].map(m=>[m[1],m[2]]));
    for(const fg of ['text-primary','text-secondary','accent']){
      for(const bg of ['bg','surface','surface-elevated'])assert.ok(ratio(color[fg],color[bg])>=4.5,selector+fg+'/'+bg);
    }
    assert.ok(ratio(color['on-accent'],color.accent)>=4.5);
  }
});

test('card banners compose the shared scene and both class sprites as each image arrives',async()=>{
  const {context}=await mountStudio();
  const vm=require('node:vm'),images=[],calls=[];
  context.Image=class {constructor(){this.naturalWidth=128;this.naturalHeight=128;images.push(this);}};
  context.location.href='http://localhost:8000/';
  context.record=(slot,image)=>calls.push([slot,image]);
  vm.runInContext(`const choice=ProceduralSprites.drawChoice;
    ProceduralSprites.drawChoice=(ctx,x,y,s)=>{record(s.side,s.icon);choice(ctx,x,y,s);}`,context);
  const art=vm.runInContext(`renderCardBanner({preview_path:'/generated/test/activity.json',config:{archetype:'classifier',theme:{title:'Glass Hall',
    class0Sprite:'assets/hero.png',sprites:{class1_asset:'assets/scout.png'}}}},'/generated/test/activity.json',true)`,context);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(art.className,'card-banner result-banner');
  assert.equal(art.children.length,1);
  assert.equal(art.hidden,false);
  assert.deepEqual(calls,[[0,undefined],[1,undefined]]);
  assert.deepEqual(images.map(i=>i.src),['hero','scout'].map(n=>'http://localhost:8000/generated/test/assets/'+n+'.png'));
  images[1].onload();images[0].onload();
  assert.deepEqual(calls.slice(-2),[[0,images[0]],[1,images[1]]]);
});

test('theme buttons expose named icons and native keyboard controls',async()=>{
  const html=require('node:fs').readFileSync(require('node:path').join(__dirname,'index.html'),'utf8');
  const header=html.match(/<div class="controls">([\s\S]*?)<\/header>/)[1];
  assert.deepEqual([...header.matchAll(/<button id="([^"]+)"/g)].map(m=>m[1]),
    ['mode-dark','mode-light','mode-invert','savedToggle']);
  const {get,context}=await mountStudio();
  for(const [mode,label] of [['dark','Dark'],['light','Light'],['invert','High contrast']]){
    const markup=header.match(new RegExp('<button id="mode-'+mode+'"([^>]*)>(.*?)</button>')) ;
    for(const attr of ['aria-label','title'])assert.ok(markup[1].includes(attr+'="'+label+' theme"'));
    assert.match(markup[2],/^<svg width="16" height="16"[^>]*aria-hidden="true"/);
    assert.equal(markup[2].replace(/<[^>]+>/g,''),'');
    get('mode-'+mode).onclick();
    assert.equal(context.document.documentElement.dataset.theme,mode);
  }
});

test('generation failures display the backend reason as text',async()=>{
  const {get,context}=await mountStudio();
  const reason='Chat endpoint returned HTTP 401: invalid gateway key';
  context.fetch=async()=>({ok:false,status:502,json:async()=>({error:reason})});
  get('theme').value='Haunted forest';await get('composer').onsubmit({preventDefault(){}});
  assert.equal(get('thread').children[1].textContent,reason);
});

test('classifier hub accepts a one-star unlock and isolates generated game progress',async()=>{
  const {get,listeners,context,item}=await mountStudio();
  const first={...item,levels:{1:'/generated/A_L1.json',2:'/generated/A_L2.json'}};
  const second={...item,levels:{1:'/generated/B_L1.json',2:'/generated/B_L2.json'}};
  Object.assign(context,{first,second});
  const vm=require('node:vm');
  vm.runInContext("ArcadeTutorial.finish('/generated/A.json');ArcadeTutorial.finish('/generated/B.json');play(first,null,1)",context);
  const stage=get('stage');
  const send=data=>listeners.message({origin:'http://localhost:8000',source:stage.contentWindow,data:{
    archetype:item.game,level:Number(stage.src.searchParams.get('level')),run:stage.src.searchParams.get('run'),...data}});
  send({type:'ARCADE_PROGRESS',passed:true,accuracy:75,stars:1,score:120});
  send({type:'ARCADE_SELECT',targetLevel:2});
  assert.equal(stage.src.searchParams.get('config'),first.levels[2]);
  vm.runInContext('play(second,null,2)',context);
  send({type:'ARCADE_SELECT',targetLevel:2});
  assert.equal(stage.src.searchParams.get('config'),second.levels[1]);
});

test('sorter starts at stage one and carries wave score through a one-star clear',async()=>{
  const {get,listeners,context,item}=await mountStudio();
  const game='Signal-Sorter',levels={1:'/generated/relay_L1.json',2:'/generated/relay_L2.json'};
  context.sorter={...item,game,levels};
  require('node:vm').runInContext('play(sorter,null,1)',context);
  const stage=get('stage'),params=stage.src.searchParams;
  assert.equal(params.get('mode'),'level');
  assert.equal(params.get('level'),'1');
  const send=type=>listeners.message({origin:'http://localhost:8000',source:stage.contentWindow,
    data:{type,archetype:game,level:1,run:params.get('run'),passed:true,accuracy:65,stars:1,score:400,totalScore:400}});
  send('ARCADE_PROGRESS');
  send('ARCADE_NEXT');
  assert.equal(stage.src.searchParams.get('config'),levels[2]);
  assert.equal(stage.src.searchParams.get('priorScore'),'400');
});

test('landing cards and creation selector expose only the two featured games',async()=>{
  const {get,context,item}=await mountStudio();
  context.fetch=async()=>({ok:true,json:async()=>({items:['Alert-Dial','Feature-Classifier','Signal-Sorter'].map(game=>({...item,game})),health:{model:'test'}})});
  await require('node:vm').runInContext('refresh()',context);
  assert.equal(get('catalog').children.length,2);
  assert.equal(get('game').children.length,2);
  assert.deepEqual(get('catalog').children.map(card=>card.children[1].children.length),[3,3]);
  assert.deepEqual(get('catalog').children.map(card=>card.children[1].children[1].textContent),['Feature Classifier','Signal Sorter']);
});

test('generating, changing tiers and revising mount the active version in the wide header',async()=>{
  const vm=require('node:vm');
  for(const [game,archetype] of [['Feature-Classifier','classifier'],['Signal-Sorter','sorter']]){
    const {get,context,listeners}=await mountStudio();
    const frames=[],posts=[];
    const base=require('../arcade/'+game+'/source/default.json');
    const levels={1:'/generated/draft_L1.json',2:'/generated/draft_L2.json'};
    const revision='/generated/revision_L2.json';
    const scenes=['conservatory','industrial_lab','noir_street'];
    const configs=scenes.map((sceneType,i)=>({...base,theme:{...base.theme,title:'Campaign '+i},
      environment:{sceneType},titleScreen:{artStyle:i===2?'noir_brass':'industrial_steel'}}));
    context.record=(canvas,data,tier)=>frames.push({canvas,data,tier});
    vm.runInContext(`const renderPreview=cardPreview;
      cardPreview=(canvas,data,plan,tier)=>{
        const paint=renderPreview(canvas,data,plan,tier);
        return (...args)=>{paint(...args);if(canvas.width===960)record(canvas,data,tier);};
      };`,context);
    context.fetch=async(url,opts)=>{
      if(opts?.method==='POST'){
        posts.push(url);
        const revised=url.endsWith('chat-refine');
        return {ok:true,json:async()=>({ok:true,levels:revised?{...levels,2:revision}:levels,
          config_path:revised?revision:levels[1],config:configs[revised?2:0]})};
      }
      if(url===levels[2])return {ok:true,json:async()=>configs[1]};
      if(url==='/api/catalog')return {ok:true,json:async()=>({items:[],health:{model:'test'}})};
      throw Error('Unexpected level fetch '+url);
    };
    async function submit(message){
      get('theme').value=message;
      await get('composer').onsubmit({preventDefault(){}});
      await new Promise(resolve=>setImmediate(resolve));
    }
    get('game').value=game;
    await submit('Generate a conservatory');
    assert.equal(frames.at(-1).data,configs[0]);
    const stage=get('stage');
    function send(type){
      listeners.message({origin:context.location.origin,source:stage.contentWindow,data:{type,run:stage.src.searchParams.get('run'),
        level:Number(stage.src.searchParams.get('level')),archetype:game,passed:true,accuracy:100,stars:3}});
    }
    if(archetype==='classifier'){send('ARCADE_PROGRESS');send('ARCADE_NEXT');}
    send('ARCADE_PROGRESS');send('ARCADE_NEXT');
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(stage.src.searchParams.get('config'),levels[2]);
    assert.equal(frames.at(-1).data,configs[1]);assert.equal(frames.at(-1).tier,2);
    get('reviseGame').onclick();
    await submit('Make this level noir');
    assert.deepEqual(posts,['/api/generate','/api/chat-refine']);
    assert.equal(frames.at(-1).data,configs[2]);assert.equal(frames.at(-1).tier,2);
    assert.notEqual(frames.at(-1).canvas,frames[0].canvas);
  }
});
