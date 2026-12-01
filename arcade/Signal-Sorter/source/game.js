const buildWave=typeof module==='undefined'?conduitWave:require('./game_logic').conduitWave;
const sceneWorld = typeof module === 'undefined' ? ProceduralWorld : require('../../procedural_world');
function sorterPresentation(data){
  const env=sceneWorld.environment(data);
  const t=data.theme,room=t.environment||{},name=room.setting_name||t.title;
  const reef=/reef|ocean|abyss/i.test(name),forest=/garden|forest|orchard/i.test(name);
  const palette=t.palette||{};
  return {...data,theme:{emitterLabel:name+' Emitter',coreALabel:name+' Alpha',coreBLabel:name+' Beta',
    sinkLabel:'Static Ground',lowLabel:'Low / Sine',highLabel:'High / Twin',lowColor:palette.team0||'#56e1cc',
    highColor:palette.team1||'#ffa86c',...t},titleScreen:{catchyTitle:t.title,divisionBadge:name,
    tagline:'Route the carriers. Ground the interference.',fontStyle:'cyber_mono',
    artStyle:reef?'abyssal_neon':forest?'botanical_parchment':'industrial_steel',...data.titleScreen},
    environment:{weather:{type:reef?'bubbles':'dust',intensity:.3,tint:t.accent},particles:{type:'stars',density:.2,tint:'#aacedd'},
      ...env,platform:{material:forest?'wood_deck':'steel_grating',borderStyle:'bolted_frame',
        deckFill:room.primary_color||'#203943',gridLine:room.secondary_color||'#45616c',borderAccent:room.accent_color||'#94cabe',
        sceneryLayout:'compact',...env.platform}}};
}
const boardFactory=typeof module==='undefined'?createConduitBoard:require('../../signal_board').createConduitBoard;
function createRound(config,stage=1){
  return boardFactory(buildWave,config,stage);
}
function waveform(ctx,x,y,w,h,band,dirty,time,color){
  ctx.strokeStyle=color;ctx.beginPath();
  for(let i=0;i<=32;i++){
    const a=i/32*Math.PI*2+time*3;
    const wave=band===2?Math.sin(a*7)*Math.cos(a*11):band===1?Math.sin(3*a)*Math.cos(a):Math.sin(a);
    const py=y+h*(wave+(dirty?.22*Math.sin(a*16):0));
    if(i)ctx.lineTo(x+i*w/32,py);else ctx.moveTo(x,py);
  }
  ctx.stroke();
}
if(typeof module!=='undefined')module.exports={createRound,sorterPresentation};

function pipelineTarget(){
  const pos=pilot.pos(),points=round.state.points;
  const nodes=Object.keys(round.state.switches).filter(id=>round.fixtures[id]).map(id=>({id,x:points[id][0],y:points[id][1]}));
  return WorldEngine.nearby(pos,[...nodes,...world.hazards]);
}
function pipelineInteract(){
  const target=pipelineTarget();
  if(!target||guideStep>=0||round.state.done)return;
  if(target.id in round.state.switches){
    round.toggle(target.id);
    if(!switchPresses.has(round))switchPresses.set(round,{});
    switchPresses.get(round)[target.id]=round.state.time;
  }
  else target.active=!target.active;
  chime(440);
}
function pipelineHint(target){
  if(!target)return 'Approach a switch and press E or Space.';
  const id=target.id,value=round.state.switches[id];
  if(value===undefined)return '[E] Toggle vent';
  if(id==='INV'||id==='FLT')return '[E] '+id+' '+(value?'ON → OFF':'OFF → ON');
  const names=['LEFT','RIGHT','DOWN'];
  return '[E] Flip Switch '+id+' · '+names[value]+' → '+names[(value+1)%3];
}
function renderPipeline(){
  const s=round.state,t=config.theme,guided=guideStep>=0;
  view={points:s.score,stars:s.stars,accuracy:s.snr};
  $('title').textContent=t.title+' · Stage '+Math.max(1,tier);
  $('guide').hidden=!guided;$('skip').hidden=false;$('continue').disabled=false;
  $('instruction').textContent=lines[guideStep]||'';$('continue').textContent=guideStep===lines.length-1?'START':'NEXT';
  $('help').hidden=guided;
  if(!s.done||guided){cleared.hidden=true;return;}
  passed=Boolean(s.stars);
  const total=priorWaveScore+s.score;
  if(!reported){
    ArcadeProgress.record(gameId,tier,s.stars,s.score);
    report('ARCADE_PROGRESS',passed,s.snr);reported=true;emit(passed?'win':'fail');
  }
  cleared.hidden=false;cleared.replaceChildren();
  const title=document.createElement('h2'),summary=document.createElement('p');
  title.textContent=passed?'STAGE '+tier+' CLEARED!':'CORE OVERLOAD';
  summary.textContent=(passed?'★'.repeat(s.stars)+'☆'.repeat(3-s.stars)+' · ':'')+'Wave Score '+s.score+' · Total Score '+total+' · SNR '+s.snr+'%';
  cleared.append(title,summary);
  if(passed&&tier<lastLevel)cleared.append(button('NEXT LEVEL',advance));
  cleared.append(button(passed&&s.stars<3?'REPLAY STAGE FOR 3 STARS':'RETRY STAGE',()=>start(config,configPath)),button('STAGE SELECT',quitToMenu));
}
function pipelineFrame(dt,now){
  const s=round.state,t=config.theme,w=mapWidth(),h=floorHeight();
  let handler={...pilot.pos(),moving:false,facing:1};
  if(startScreen.hidden&&guideStep<0&&!s.done){
    let x=0,y=0;
    for(const key of held){x+=movement[key][0];y+=movement[key][1];}
    handler=pilot.step(Math.sign(x),Math.sign(y),dt);
    if(handler.contact==='interact')pipelineInteract();
    const last=s.event;
    round.tick(dt);
    if(last!==s.event)chime(s.event.ok?680:160);
    if(s.done)renderPipeline();
  }
  const target=pipelineTarget();
  if(s.event&&!s.event.ok&&s.time-s.event.time<.3&&!s.done)ctx.translate(Math.sin(now*.1)*2,0);
  for(const v of world.hazards)ProceduralSprites.drawVentGrate(ctx,v,w,h,{accent,now});
  const {occupied,badges}=drawPipeline(ctx,round,w,h,t,now,target?.id);
  for(const o of world.obstacles){
    drawWorldProp(o,o.x*w,o.y*h,now);
    occupied.push({...ProceduralSprites.footprint(o.x*w,o.y*h,20,36)});
  }
  for(const v of world.hazards)occupied.push({...ProceduralSprites.footprint(v.x*w,v.y*h,15,6),destination:{point:v,action:'interact'}});
  ProceduralSprites.drawHandlerAvatar(ctx,handler.x*w,handler.y*h,{...handler,style:handlerStyle,accent,now});
  occupied.push({...ProceduralSprites.footprint(handler.x*w,handler.y*h,13,35)});
  if(target&&!target.id)badges.unshift({x:target.x*w,y:target.y*h+9,label:'[E] Vent',destination:{point:target,action:'interact'}});
  drawHardwareBadges(badges,occupied,w,h);
  $('objective').textContent=pipelineHint(target);
  $('progress').textContent=String(s.resolved).padStart(2,'0')+' / '+s.total+' PACKETS RESOLVED';
  $('metric').textContent='SNR '+s.snr+'% · Wave Score '+s.score;
  $('callout').textContent=s.shift?'CARRIER FREQUENCY SHIFT · Engage INV':'';
  for(let i=0;i<2;i++){
    const label=i?t.coreBLabel:t.coreALabel;
    $('core'+i).textContent=label+' · Buffer '+s.buffers[i]+' · Heat '+s.heat[i]+'/5';
    $('buffer'+i).value=s.buffers[i];$('buffer'+i).max=s.total;
    $('heat'+i).value=s.heat[i];
  }
  $('detail').textContent=Object.entries(s.switches).map(([id,v])=>id+' '+(['FLT','INV'].includes(id)?(v?'ON':'OFF'):['LEFT','RIGHT','DOWN'][v])).join(' · ');
  const next=round.lookahead();
  for(let i=0;i<2;i++){
    const p=next[i],screen=$('wave'+i),g=screen.getContext('2d');
    g.clearRect(0,0,100,24);
    const band=p?.band;
    const channel=[t.lowLabel,t.highLabel][band];
    const frequency=['LOW / SINE','HIGH / TWIN','NOISE / JAGGED'][band];
    const label=channel&&channel.toUpperCase()!==frequency?channel+' · '+frequency:frequency;
    $('next'+i).textContent='NEXT '+(i+1)+' · '+(p?label+(p.dirty?' + STATIC':'')+' · '+p.eta.toFixed(1)+'s TO SWITCH':'—');
    if(p)waveform(g,0,12,100,8,band,p.dirty,s.time,band===1?t.highColor:t.lowColor);
  }
}
