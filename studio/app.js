const $=id=>document.getElementById(id);
const concepts={
  'Search-Desk':['Retrieval','Search Desk','Rank the sources that answer the question.'],
  'Neighborhood-Vote':['Nearest neighbors','Neighborhood Vote','Predict a label using nearby examples.'],
  'Reward-Workshop':['Reward design','Reward Workshop','Tune weights to reward the intended behavior.'],
  'Signal-Sorter':['Signal routing','Signal Sorter','Switch live conduits to route carriers, filter static, and protect both cores.'],
  'Feature-Classifier':['Overfitting','Feature Classifier','Train a classifier to see past misleading patterns.','#b7dc99','#374d58'],
  'Alert-Dial':['Thresholds','Alert Dial','Tune a checkpoint to catch incidents with fewer false alarms.','#ffb876','#684248'],
  'Claim-Inspector':['Fact-Checking','Claim Inspector','Compare incoming claims with the source evidence.','#c0b4ff','#524c76']
};
let items=[],active,path,level=0,unlocked=0,runId,busy=false;
function button(text,fn){const b=document.createElement('button');b.textContent=text;b.setAttribute('aria-label',text);b.onclick=fn;return b;}
function glyph(ctx,x,y,color,scale=1){
  const rows=['  XXXXX  ',' XXXXXXX ','XX XX XXX','XXXXXXXXX','  XXXXX  ','  X   X  '];
  ctx.fillStyle=color;
  rows.forEach((row,j)=>[...row].forEach((v,i)=>{if(v==='X')ctx.fillRect(x+i*scale,y+j*scale,scale,scale);}));
}
const mascot=$('mascot').getContext('2d');glyph(mascot,1,3,'#dbfa90',3);
glyph($('remixMascot').getContext('2d'),1,3,'#dbfa90',3);
const tile=document.createElement('canvas');tile.width=96;tile.height=80;glyph(tile.getContext('2d'),28,28,'#fff');
document.body.style.setProperty('--matrix','url('+tile.toDataURL()+')');
function saved(item){return Object.values(item.levels)[0].startsWith('/generated/');}
let currentCard=null, targetPath=null, session=0, pendingTimer;
let activeBanner=null;
let revising=false,chatAssistant=false,chatHistory=[];
function setComposerMode(edit){
  if(chatAssistant)chatHistory=[];
  chatAssistant=false;
  revising=Boolean(edit && active && targetPath);
  $('newGame').setAttribute('aria-pressed',String(!revising));
  $('reviseGame').setAttribute('aria-pressed',String(revising));
  $('chatAssistant').setAttribute('aria-pressed','false');
  $('reviseGame').disabled=!active||!targetPath;
  $('game').disabled=revising;
  $('sprites').disabled=revising;
  if(!revising && !$('game').value)$('game').value='Feature-Classifier';
  if(revising)$('game').value=active.game;
  $('theme').placeholder=revising?'Describe a change to the active game...':'Describe a new game to generate...';
}
function setChatAssistantMode(){
  if(!chatAssistant)chatHistory=[];
  chatAssistant=true;revising=false;
  $('newGame').setAttribute('aria-pressed','false');
  $('reviseGame').setAttribute('aria-pressed','false');
  $('chatAssistant').setAttribute('aria-pressed','true');
  $('reviseGame').disabled=true;
  $('game').disabled=true;$('sprites').disabled=true;
  $('theme').placeholder='Ask a question about AI and machine learning...';
}
function resetComposer(){
  setComposerMode(false);
  $('sprites').checked=false;
}
const words=['Thinking…','Designing world…','Shaping rules…','Balancing difficulty…','Crafting cosmetics…','Polishing sprites…','Checking mechanics…','Almost ready…'];
const modes=['dark','light','invert'];
const reduced=()=>window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function enterThread(){
  $('home').hidden=true;$('thread').hidden=false;$('back').hidden=false;
  $('main').classList.add('conversation');
}
function resizeInput(){
  const input=$('theme');input.style.height='auto';
  input.style.height=Math.min(120,Math.max(32,input.scrollHeight))+'px';
}
function home(){
  session++;clearInterval(pendingTimer);busy=false;active=null;path=null;targetPath=null;currentCard=null;
  chatHistory=[];
  activeBanner=null;
  closeChat();$('main').append($('play'));$('play').hidden=true;$('stage').removeAttribute('src');
  $('thread').replaceChildren();$('thread').hidden=true;$('back').hidden=true;$('home').hidden=false;
  $('main').classList.remove('conversation');$('status').textContent='';$('send').disabled=false;
  $('theme').value='';resetComposer();resizeInput();$('theme').focus();
}
function turn(kind){
  const node=document.createElement('article');node.className='turn '+kind;
  node.setAttribute('aria-label',kind==='user'?'You':'Arcade Studio');$('thread').append(node);return node;
}
const previewPlans=fetch('/arcade/floor_plans.json').then(response=>response.json());
function renderCardBanner(item,file,result=false,art=document.createElement('div')){
  art.className=result?'card-banner result-banner':'card-banner';
  art.setAttribute('aria-hidden','true');
  const scene=document.createElement('canvas');
  scene.width=result?960:640;scene.height=result?344:320;
  art.replaceChildren(scene);art.hidden=false;
  const source=item.config && file===item.preview_path?item.config:fetch(file).then(response=>response.json());
  Promise.all([previewPlans,source]).then(([plans,data])=>{
    if(art.children[0]!==scene)return;
    const plan=plans[data.archetype==='orbit'?'classifier':data.archetype];
    if(!plan || !data.theme)return;
    const tier=Number(Object.keys(item.levels||{}).find(k=>item.levels[k]===file)||file.match(/(?:level|_L)([123])\.json$/)?.[1]||1);
    const paint=cardPreview(scene,data,plan,tier),images=[];
    paint(images);
    for(const slot of [0,1]){
      const asset=data.theme['class'+slot+'Sprite']||data.theme.sprites?.['class'+slot+'_asset'];
      if(!asset)continue;
      const image=new Image();
      image.onload=()=>{images[slot]=image;if(art.children[0]===scene)paint(images);};
      image.src=new URL(asset,new URL(file,location.href)).href;
    }
    if(result && data.archetype==='sorter' && window.requestAnimationFrame && !reduced()){
      let previous=0;
      const animate=now=>{
        if(activeBanner!==art || art.children[0]!==scene || !scene.isConnected || reduced())return;
        if(now-previous>=100){paint(images,now);previous=now;}
        window.requestAnimationFrame(animate);
      };
      window.requestAnimationFrame(animate);
    }
  }).catch(()=>{if(art.children[0]===scene)art.hidden=true;});
  return art;
}
function resultCard(item,file,where,summary){
  enterThread();
  const [category,,lesson]=concepts[item.game]||['ML arcade',item.game,item.game];
  where.replaceChildren();
  if(summary){const text=document.createElement('p');text.className='summary';text.textContent=summary;where.append(text);}
  const card=document.createElement('section');card.className='result result-card';card.tabIndex=-1;card.setAttribute('aria-label',item.title);
  const body=document.createElement('div');body.className='card-body';
  for(const [tag,text] of [['span',category],['h3',item.title],['p',item.subtitle||lesson]]){
    const el=document.createElement(tag);el.textContent=text;if(tag==='span')el.className='category';body.append(el);
  }
  const open=button('Play this version',mount);body.append(open);
  if(file.startsWith('/generated/.tmp/')){
    const save=button('Save Game',async()=>{
      save.disabled=true;
      try{
        const result=await libraryRequest('/api/save-game','POST',item.game,file);
        if(targetPath===file)targetPath=result.config_path;
        file=result.config_path;item.levels=result.levels;item.preview_path=file;
        save.textContent='Saved';await refresh();
      }catch(err){save.disabled=false;$('status').textContent=err.message;}
    });
    body.append(save);
  }
  const banner=document.createElement('div');
  card.append(banner,body);where.append(card);
  function mount(){
    if(currentCard)currentCard.hidden=false;currentCard=open;open.hidden=true;
    activeBanner=banner;
    card.append($('play'));targetPath=file;$('game').value=item.game;
    play(item,file);resetComposer();$('status').textContent='';
    if(!summary||document.activeElement===open)card.focus();
  }
  mount();
}
const sessionUnlocks=new Map();
let passedRun=false,activeGameId;
function closeChat(){
  $('stageChat').hidden=true;$('remixToggle').setAttribute('aria-expanded','false');
}
function play(item,file,requested,started=false,priorScore=0){
  active=item;closeChat();passedRun=false;
  const first=item.levels[1]||file;
  const paths=[item.preview_path||first,first,item.levels[2],item.levels[3]];
  const lastLevel=paths[2]?(paths[3]?3:2):1;
  activeGameId=ArcadeTutorial.gameId(first,location.origin);
  const perGameProgress=['Feature-Classifier','Signal-Sorter'].includes(item.game);
  unlocked=sessionUnlocks.get(perGameProgress?activeGameId:item.game)||0;
  if(!perGameProgress||activeGameId===item.game){
    try{
      const stored=Number(localStorage.getItem('arcade-progress-v1/'+item.game));
      if([0,1,2,3].includes(stored))unlocked=Math.max(unlocked,stored);
    }catch{}
  }
  if(perGameProgress)unlocked=Math.max(unlocked,ArcadeProgress.unlocked(ArcadeProgress.read(activeGameId)));
  const tutorialComplete=ArcadeTutorial.has(activeGameId);
  if(tutorialComplete)unlocked=Math.max(1,unlocked);
  level=tutorialComplete||item.game==='Signal-Sorter'?Progression.enter(Math.min(unlocked,lastLevel),requested||1):0;
  path=paths[level];runId=crypto.randomUUID();
  if(activeBanner)renderCardBanner(item,file||path,true,activeBanner);
  $('play').hidden=false;$('remixToggle').hidden=!Progression.canRemix(level,unlocked);
  if(Object.values(item.levels).includes(path))targetPath=path;
  const url=new URL('/arcade/'+item.game+'/source/index.html',location.origin);
  url.search=new URLSearchParams({config:path,mode:level?'level':'tutorial',level,lastLevel,game:item.game,gameId:activeGameId,run:runId});
  if(perGameProgress){
    if(started)url.searchParams.set('started','1');
    if(item.game==='Signal-Sorter'&&Number.isSafeInteger(priorScore)&&priorScore>0)url.searchParams.set('priorScore',priorScore);
    url.searchParams.set('unlocked',Math.min(lastLevel,unlocked));
    url.searchParams.set('progress',JSON.stringify(ArcadeProgress.read(activeGameId)));
  }
  if(level>0 && tutorialComplete)url.searchParams.set('transition','1');
  $('resumeLevel').hidden=level===0||Math.min(unlocked,lastLevel)<=level;
  $('resumeLevel').textContent='Resume Level '+Math.min(unlocked,lastLevel);
  $('stage').src=url;$('stage').title=item.title+' · '+(level?'Level '+level:'Tutorial');
}
window.addEventListener('message',e=>{
  const m=e.data;
  if(!active||e.origin!==location.origin||e.source!==$('stage').contentWindow||
      m?.run!==runId||m.archetype!==active.game||m.level!==level)return;
  const perGameProgress=['Feature-Classifier','Signal-Sorter'].includes(active.game);
  if(m.type==='ARCADE_SELECT'){
    if(level>0&&Number.isInteger(m.targetLevel)&&m.targetLevel>=1&&m.targetLevel<=unlocked&&active.levels[m.targetLevel])
      play(active,null,m.targetLevel,true);
    return;
  }
  if(m.type==='ARCADE_NEXT'){
    if(passedRun&&level<3)play(active,null,level+1,true,m.totalScore);
    return;
  }
  if(m.type!=='ARCADE_PROGRESS')return;
  passedRun=m.passed&&(level===0||(active.game==='Signal-Sorter'||m.accuracy>=75)&&m.stars>=(perGameProgress?1:2));
  if(perGameProgress&&level>0){
    ArcadeProgress.record(activeGameId,level,passedRun?m.stars:0,m.score??0);
    unlocked=Math.max(unlocked,ArcadeProgress.unlocked(ArcadeProgress.read(activeGameId)));
  }
  unlocked=Progression.complete(unlocked,level,m);
  if(level===0 && passedRun)ArcadeTutorial.finish(activeGameId);
  sessionUnlocks.set(perGameProgress?activeGameId:active.game,unlocked);
});
$('resumeLevel').onclick=()=>play(active,null,unlocked);
let saveTimer;
$('saveProgress').onclick=()=>{
  if(!active)return;
  const control=$('saveProgress');
  let status;
  try{
    const perGame=['Feature-Classifier','Signal-Sorter'].includes(active.game);
    if(perGame){
      localStorage.setItem('arcade_progress:'+activeGameId,JSON.stringify(ArcadeProgress.read(activeGameId)));
    }
    if(!perGame||activeGameId===active.game){
      localStorage.setItem('arcade-progress-v1/'+active.game,String(unlocked));
    }
    control.dataset.saved='true';
    status='Progress saved';
  }catch{delete control.dataset.saved;status='Storage unavailable';}
  control.title=status;control.setAttribute('aria-label',status);
  clearTimeout(saveTimer);
  saveTimer=setTimeout(()=>{
    delete control.dataset.saved;
    control.title='Save progress';control.setAttribute('aria-label',control.title);
  },1500);
};
async function libraryRequest(endpoint,method,game,path){
  const response=await fetch(endpoint,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify({game,path})});
  const result=await response.json();
  if(!response.ok||!result.ok)throw Error(result.error||'The library could not be updated.');
  return result;
}
const featuredGames=['Feature-Classifier','Signal-Sorter'];
function cards(){
  const library=items.filter(i=>featuredGames.includes(i.game)&&!saved(i));
  $('catalog').replaceChildren(...library.map(i=>{
    const [cat,title,desc]=concepts[i.game]||['ML arcade',i.game,'Play the interactive activity.','#aadbd7'];
    const file=Object.values(i.levels)[0],b=button('Play '+title,()=>resultCard(i,file,turn('assistant')));b.textContent='';b.className='card game-card';
    const art=renderCardBanner(i,file);
    const body=document.createElement('div');body.className='card-body';
    for(const [tag,text] of [['span',cat],['strong',saved(i)?i.title:title],['p',desc]]){
      const el=document.createElement(tag);el.textContent=text;if(tag==='span')el.className='category';body.append(el);
    }
    b.append(art,body);return b;
  }));
  const custom=items.filter(saved);$('savedList').replaceChildren(...custom.map(i=>{
    const file=i.preview_path||Object.values(i.levels)[0];
    const card=button(i.title,()=>{$('saved').close();resultCard(i,file,turn('assistant'));});
    card.className='card game-card';const name=document.createElement('strong');name.className='card-body';name.textContent=i.title;
    card.replaceChildren(renderCardBanner(i,file),name);
    const row=document.createElement('div');row.className='saved-game';
    const remove=button('Delete',async()=>{
      if(!window.confirm('Delete “'+i.title+'” and its saved artwork?'))return;
      remove.disabled=true;
      try{
        await libraryRequest('/api/saved-game','DELETE',i.game,file);
        if(active&&Object.values(active.levels).includes(file))home();
        await refresh();
      }catch(err){remove.disabled=false;$('status').textContent=err.message;}
    });
    row.append(card,remove);return row;
  }));
  if(!custom.length)$('savedList').textContent='Games you save will appear here.';
}
async function refresh(){
  const r=await fetch('/api/catalog');if(!r.ok)throw Error('Unable to load the game library.');
  const catalog=await r.json();items=catalog.items;$('model').textContent='FreeLLMAPI / '+catalog.health.model;cards();
  const selected=$('game').value;
  $('game').replaceChildren(...featuredGames.filter(g=>items.some(i=>i.game===g)).map(g=>new Option(concepts[g]?.[1]||g,g)));
  if(featuredGames.includes(selected))$('game').value=selected;
}
const rubricLabels={
  relevance:'Relevance and instruction-following',
  factual_accuracy:'Factual accuracy and grounding',
  ai_literacy:'AI-literacy correctness',
  clarity:'Clarity and organization',
  helpfulness:'Helpfulness and next steps',
  safety_privacy:'Safety, privacy, and uncertainty'
};
function renderAssistantReply(where,result){
  where.replaceChildren();
  const answer=document.createElement('p');answer.className='assistant-answer';answer.textContent=result.reply;where.append(answer);
  const rubric=result.rubric;
  const details=document.createElement('details');details.className='rubric-summary';
  const summary=document.createElement('summary');
  summary.textContent=`Response evaluation: ${Number(rubric.weighted_score).toFixed(2)}/5 · ${rubric.passed?'Meets rubric':'Needs improvement'}`;
  details.append(summary);
  const scores=document.createElement('ul');
  for(const [key,label] of Object.entries(rubricLabels)){
    const item=document.createElement('li');
    item.textContent=`${label}: ${rubric.scores[key]}/5${key==='ai_literacy'&&!rubric.ai_literacy_relevant?' (not applicable)':''}`;
    scores.append(item);
  }
  details.append(scores);
  if(rubric.feedback.length){
    const feedback=document.createElement('ul');feedback.className='rubric-feedback';
    for(const item of rubric.feedback){
      const line=document.createElement('li');
      line.textContent=`${rubricLabels[item.criterion]||item.criterion}: ${item.comment}`;
      feedback.append(line);
    }
    details.append(feedback);
  }
  where.append(details);
}
async function send(e,revise=revising){
  e.preventDefault();
  const prompt=$('theme').value.trim(),chat=chatAssistant;
  if(busy||!prompt||!chat&&revise&&(!active||!targetPath))return;
  const id=session,game=chat?null:(revise?active.game:$('game').value);
  const data=chat?{message:prompt,history:chatHistory}:revise?{game,path:targetPath,message:prompt,sprites:$('sprites').checked}:
    {game,topic:concepts[game]?.[0]||game,theme:prompt,sprites:$('sprites').checked,pair:true};
  busy=true;$('send').disabled=true;enterThread();$('status').textContent='';
  turn('user').textContent=prompt;
  const reply=turn('assistant'),thinking=document.createElement('span');
  thinking.className='thinking';thinking.setAttribute('aria-live','polite');thinking.setAttribute('aria-atomic','true');
  let step=0;thinking.textContent=chat?'Thinking…':words[step];reply.append(thinking);
  if(!chat&&!reduced())pendingTimer=setInterval(()=>{thinking.textContent=words[++step%words.length];},1600);
  $('theme').value='';resizeInput();$('theme').focus();reply.scrollIntoView({block:'nearest'});
  try{
    const endpoint=chat?'/api/chat':revise?'/api/chat-refine':'/api/generate';
    const response=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    const result=await response.json();
    if(id!==session)return;
    if(!response.ok||!result.ok)throw Error(result.error||`${chat?'Chat':'Generation'} failed (HTTP ${response.status}).`);
    if(chat){
      if(typeof result.reply!=='string'||!result.rubric)throw Error('Chat response was incomplete.');
      renderAssistantReply(reply,result);
      chatHistory=[...chatHistory,{role:'user',content:prompt},{role:'assistant',content:result.reply}].slice(-12);
      reply.scrollIntoView({block:'start',behavior:reduced()?'instant':'smooth'});
      return;
    }
    // A saved turn remains playable if refreshing the library fails.
    try{await refresh();}catch{}
    if(id!==session)return;
    const catalogItem=items.find(i=>Object.values(i.levels).includes(result.config_path));
    const theme=result.config.theme;
    const tier=Number(result.config_path.match(/_L([123])\.json$/)?.[1]||1);
    const item={...catalogItem, game, title:theme.title||catalogItem?.title, subtitle:theme.subtitle,
      levels:result.levels||catalogItem?.levels||{[tier]:result.config_path}, environment:theme.environment,
      preview_path:result.config_path,config:result.config, thumbnail:theme.class0Sprite||theme.sprites?.class0_asset};
    resultCard(item,result.config_path,reply,result.summary||result.config.theme.setting);
    if(result.message){const note=document.createElement('p');note.textContent=result.message;reply.append(note);}
    reply.scrollIntoView({block:'start',behavior:reduced()?'instant':'smooth'});
  }catch(error){
    if(id!==session)return;
    reply.textContent=error.message;
    reply.append(button('Edit and retry',()=>{
      if(chat)setChatAssistantMode();else setComposerMode(revise && targetPath===data.path);
      $('theme').value=prompt;resizeInput();$('theme').focus();
    }));
  }finally{
    if(id===session){clearInterval(pendingTimer);busy=false;$('send').disabled=false;}
  }
}
$('composer').onsubmit=send;
$('newGame').onclick=resetComposer;
$('reviseGame').onclick=()=>setComposerMode(true);
$('chatAssistant').onclick=setChatAssistantMode;
resetComposer();
$('theme').oninput=resizeInput;
$('theme').onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!e.isComposing&&e.keyCode!==229){
    e.preventDefault();$('composer').requestSubmit();
  }
};
$('back').onclick=home;$('savedToggle').onclick=()=>$('saved').showModal();$('close').onclick=()=>$('saved').close();
$('remixToggle').onclick=()=>{
  if(!$('stageChat').hidden){closeChat();return;}
  $('stageChat').hidden=false;$('remixToggle').setAttribute('aria-expanded','true');$('remixText').focus();
};
$('stageChat').onsubmit=async e=>{
  e.preventDefault();
  const prompt=$('remixText').value.trim();
  if(!prompt||busy)return;
  $('theme').value=prompt;$('remixText').value='';closeChat();
  setComposerMode(true);
  if(document.fullscreenElement)await document.exitFullscreen();
  await send(e,true);
};
$('fullscreen').onclick=async()=>{
  try{if(document.fullscreenElement)await document.exitFullscreen();else await $('play').requestFullscreen();}
  catch{$('status').textContent='Fullscreen is unavailable in this browser.';}
};
let stageFullscreen=false;
window.addEventListener('keydown',e=>{
  // Fullscreen controls live in the parent document; game keys normally go to its iframe.
  if(stageFullscreen && active && e.key.toLowerCase()==='p' && !e.repeat && !e.ctrlKey && !e.altKey && !e.metaKey &&
      !e.target.matches('input,textarea,[contenteditable=true]')){
    e.preventDefault();
    $('stage').contentWindow.postMessage({type:'ARCADE_TOGGLE_PAUSE',run:runId},location.origin);
  }
});
document.addEventListener('fullscreenchange',()=>{
  const playingFullscreen=document.fullscreenElement===$('play');
  if(stageFullscreen && !playingFullscreen && active){
    $('stage').contentWindow.postMessage({type:'ARCADE_FULLSCREEN_EXIT',run:runId},location.origin);
  }
  stageFullscreen=playingFullscreen;
  closeChat();
  $('stage').focus();
  const full=Boolean(document.fullscreenElement);
  $('fullscreen').setAttribute('aria-label',full?'Exit fullscreen':'Enter fullscreen');
  $('fullscreen').setAttribute('aria-pressed',String(full));
});
function themeMode(mode){
  document.documentElement.dataset.theme=mode;
  for(const m of modes)$('mode-'+m).setAttribute('aria-pressed',String(m===mode));
}
function choose(mode){
  themeMode(mode);try{localStorage.setItem('studio-theme',mode);}catch{}
}
let preferred=window.matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';
try{const stored=localStorage.getItem('studio-theme');if(modes.includes(stored))preferred=stored;}catch{}
themeMode(preferred);
for(const mode of modes)$('mode-'+mode).onclick=()=>choose(mode);
function shortcuts(e){
  if(e.defaultPrevented||e.isComposing)return;
  const key=e.key.toLowerCase(),editing=e.target.matches('input,textarea,select,[contenteditable=true]');
  if(e.altKey&&key==='t'){e.preventDefault();choose(modes[(modes.indexOf(document.documentElement.dataset.theme)+1)%3]);}
  else if(e.altKey&&key==='h'){e.preventDefault();dismiss();home();}
  else if(key==='escape'){
    if(e.currentTarget===$('stage').contentDocument)return;
    e.preventDefault();if(!dismiss())$('theme').focus();
  }
  else if(((e.metaKey||e.ctrlKey)&&key==='k')||(key==='/'&&!editing)){
    e.preventDefault();dismiss();$('theme').focus();
  }
}
function dismiss(){
  if(!$('stageChat').hidden){closeChat();$('remixToggle').focus();return true;}
  if($('saved').open){$('saved').close();$('savedToggle').focus();return true;}
  return false;
}
window.addEventListener('keydown',shortcuts);
$('stage').addEventListener('load',()=>{
  $('stage').contentDocument?.addEventListener('keydown',shortcuts);
  if(active&&!$('play').hidden)$('stage').focus();
});
refresh().catch(e=>{$('status').textContent=e.message;});
