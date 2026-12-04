// Hardware is anchored at its point of contact with the deck. All measurements
// below are logical pixels in the same coordinate system as the walkable plane.
const ProceduralSprites = (() => {
  const ink='#101c2b', dark='#233544', steel='#455c68', edge='#8098a0', light='#d5e5df';
  const teal='#6ce4c7', amber='#ffc477', copper='#b97249';
  const snap=Math.round, clamp=(n,min,max)=>Math.max(min,Math.min(max,n));
  function rect(c,color,x,y,w,h){
    c.fillStyle=color;c.fillRect(snap(x),snap(y),snap(w),snap(h));
  }
  function shape(c,color,points){
    c.fillStyle=color;c.beginPath();
    points.forEach(([x,y],i)=>i?c.lineTo(snap(x),snap(y)):c.moveTo(snap(x),snap(y)));
    c.fill();
  }
  const artScale=1.7;
  function sprite(c,x,y,draw){
    c.save();c.imageSmoothingEnabled=false;c.translate(snap(x),snap(y));c.scale(artScale,artScale);draw();c.restore();
  }
  function footprint(x,y,half,above,below=7){
    return {x:x-half*artScale,y:y-above*artScale,width:2*half*artScale,height:(above+below)*artScale};
  }
  function plate(c,x,y,w,h,color,highlight=edge){
    rect(c,ink,x+2,y,w-4,h);rect(c,ink,x,y+2,w,h-4);
    rect(c,color,x+2,y+2,w-4,h-4);
    rect(c,highlight,x+3,y+1,w-6,2);rect(c,highlight,x+1,y+3,2,h-7);
    rect(c,dark,x+3,y+h-4,w-6,2);
  }
  function housing(c,form,finish,accent){
    if(form==='round'||form==='orb'){
      shape(c,steel,[[-19,-8],[-15,-22],[-5,-28],[8,-28],[18,-21],[21,-8]]);
      rect(c,accent,-5,-27,12,2);
    }else if(form==='stack'||form==='tower'){
      plate(c,-11,-32,23,24,steel);
    }
    if(finish==='striped')for(let i=0;i<3;i++)rect(c,accent,-16+i*6,-10,3,7);
  }
  function shadow(c,w){
    rect(c,'#09122070',-w/2+2,0,w,5);rect(c,'#09122040',-w/2+5,5,w-6,2);
  }
  function led(c,x,y,color,time){
    rect(c,ink,x-1,y-1,5,4);
    rect(c,Math.sin(time*.004+x)>.05?color:steel,x,y,3,2);
  }
  function beacon(c,x,y,color,time){
    c.save();c.globalAlpha=.12+.06*Math.sin(time*.004);
    rect(c,color,x-5,y-3,11,7);rect(c,color,x-3,y-5,7,11);c.restore();
    rect(c,color,x-2,y-2,5,5);rect(c,light,x-1,y-2,2,2);
  }
  function glyph(c,rows,x,y,color,pixel=1){
    rows.forEach((row,j)=>{for(let i=0;i<row.length;i++)if(row[i]==='#')rect(c,color,x+i*pixel,y+j*pixel,pixel,pixel);});
  }
  const arrows=[['..#..','.##..','#####','.##..','..#..'],['..#..','..##.','#####','..##.','..#..'],['..#..','..#..','#####','.###.','..#..']];
  function wave(c,x,y,w,amp,band,dirty,time,color){
    let last=y;
    for(let i=0;i<w;i++){
      const phase=i/w*Math.PI*2+time*.004;
      const v=band===2?Math.sin(phase*5)*Math.cos(phase*3):band===1?Math.sin(phase*2):Math.sin(phase);
      const next=snap(y+amp*(v+(dirty?.3*Math.sin(phase*7):0)));
      rect(c,color,x+i,Math.min(last,next),1,Math.abs(last-next)+1);last=next;
    }
  }
  function drawTerminalConsole(c,x,y,{accent=teal,now=0,band,side=0,active=false,icon,shape:form,visualStyle}={}){
    sprite(c,x,y,()=>{
      shadow(c,42);housing(c,form,visualStyle,accent);
      plate(c,-22,-10,44,15,steel);
      rect(c,ink,-18,1,8,4);rect(c,ink,10,1,8,4);
      shape(c,ink,[[-20,-10],[-16,-29],[14,-29],[20,-12],[19,-5],[-18,-5]]);
      shape(c,edge,[[-18,-11],[-14,-27],[13,-27],[17,-11]]);
      shape(c,dark,[[-15,-13],[-12,-25],[11,-25],[14,-13]]);
      rect(c,ink,-11,-23,22,9);rect(c,'#193e48',-10,-22,20,7);
      if(band!==undefined)wave(c,-9,-19,18,2,band,false,now,accent);
      else{
        if(icon){
          const frame=Math.min(icon.naturalHeight,icon.naturalWidth);
          c.drawImage(icon,0,0,frame,frame,-14,-37,28,28);
        }else glyph(c,side%2?['.#.','###','.#.']:['###','#.#','###'],-8,-21,accent);
        rect(c,steel,-2,-20,10,2);rect(c,accent,-2,-20,active?10:5,2);
        rect(c,edge,-2,-17,6,1);
      }
      rect(c,ink,-15,-8,19,4);for(let i=0;i<4;i++)rect(c,edge,-13+i*4,-7,2,1);
      led(c,8,-7,accent,now);rect(c,steel,17,-20,3,13);
      beacon(c,18,-21,active?light:accent,now);
    });
  }
  function drawEmitterTower(c,x,y,{accent=teal,now=0,shape:form,visualStyle}={}){
    sprite(c,x,y,()=>{
      shadow(c,32);housing(c,form,visualStyle,accent);plate(c,-18,-7,36,12,steel);
      plate(c,-12,-16,24,13,dark);plate(c,-8,-24,16,12,steel);
      rect(c,ink,-3,-36,6,16);rect(c,edge,-1,-36,2,16);
      for(const [span,top] of [[16,-24],[12,-29],[8,-33]]){
        rect(c,steel,-span/2,top,span,3);rect(c,light,-span/2,top,span-2,1);
      }
      for(let i=0;i<3;i++)rect(c,accent,-7+i*5,-11,3,2);
      beacon(c,0,-37,accent,now);
    });
  }
  function drawScannerPad(c,x,y,{accent=teal,now=0,active=false,shape:form,visualStyle}={}){
    sprite(c,x,y,()=>{
      shadow(c,42);housing(c,form,visualStyle,accent);plate(c,-23,-12,46,17,steel);
      plate(c,-18,-10,36,11,dark,ink);
      for(const sx of [-1,1])for(const top of [-13,-2]){
        const left=sx<0?-22:15;
        rect(c,accent,left,top,7,2);rect(c,edge,left+(sx<0?0:5),top,2,4);
      }
      for(const dx of [-20,18])rect(c,light,dx,1,2,2);
      rect(c,active?light:accent,-14,-8+Math.floor(now/110)%6,28,2);
    });
  }
  function drawControlStation(c,x,y,{accent=teal,now=0,kind='desk',value=.5,shape:form,visualStyle}={}){
    sprite(c,x,y,()=>{
      shadow(c,38);housing(c,form,visualStyle,accent);plate(c,-16,-12,32,16,dark);
      plate(c,-21,-22,42,18,steel);
      if(kind==='gauge'||kind==='threshold'){
        plate(c,-15,-21,20,15,dark);
        const angle=-2.8+clamp(value,0,1)*2.45;
        shape(c,amber,[[-7,-12],[-4,-11],[-6+8*Math.cos(angle),-12+8*Math.sin(angle)]]);
        for(let i=0;i<3;i++)rect(c,i===2?amber:accent,9,-18+i*4,5,2);
      }else if(kind==='survey'||kind==='neighbors'){
        rect(c,accent,-1,-30,2,17);beacon(c,0,-29,accent,now);
        for(const dx of [-11,10])rect(c,edge,dx,-18,3,4);
      }else if(kind==='catalog'||kind==='retrieval'){
        for(let i=0;i<3;i++)plate(c,-15,-28+i*8,30,7,dark,accent);
      }else if(kind==='mixer'||kind==='reward'){
        for(let i=0;i<3;i++){
          rect(c,ink,-13+i*10,-19,3,10);rect(c,i===1?amber:accent,-15+i*10,-17+(i*2)%5,7,4);
        }
      }else{
        rect(c,ink,-16,-20,22,12);rect(c,'#29454c',-14,-19,18,8);
        for(let i=0;i<3;i++)rect(c,i?edge:accent,-12,-18+i*2,12-i*2,1);
        led(c,11,-17,accent,now);rect(c,amber,10,-11,5,2);
      }
    });
  }
  function switchBody(c,accent,pressed,form,finish){
    shadow(c,26);housing(c,form,finish,accent);plate(c,-15,-11,30,16,steel,accent);plate(c,-11,-13+pressed,22,13,dark);
  }
  function drawSwitchPad(c,x,y,{accent=teal,state=0,pressed=false,active=false,shape:form,visualStyle}={}){
    sprite(c,x,y,()=>{
      const dy=pressed?2:0;switchBody(c,active?light:accent,dy,form,visualStyle);
      glyph(c,arrows[state]||arrows[0],-5,-12+dy,active?light:accent,2);
    });
  }
  function drawFilterNode(c,x,y,{accent=teal,state=0,pressed=false,active=false,id='FLT',shape:form,visualStyle}={}){
    sprite(c,x,y,()=>{
      const dy=pressed?2:0;switchBody(c,active?light:accent,dy,form,visualStyle);
      const color=state?accent:edge;
      glyph(c,id==='INV'?['#...#','.###.','..#..','.###.','#...#']:['#####','.###.','..#..','..#..','..##.'],-5,-12+dy,color,2);
      rect(c,state?teal:amber,9,-5,3,2);
    });
  }
  function drawGroundSink(c,x,y,{accent=amber}={}){
    sprite(c,x,y,()=>{
      shadow(c,34);plate(c,-19,-10,38,15,dark);
      rect(c,ink,-14,-7,28,9);
      for(let i=0;i<6;i++){rect(c,copper,-13+i*5,-7,3,8);rect(c,accent,-13+i*5,-7,2,6);}
      rect(c,edge,-17,-3,2,2);rect(c,edge,15,-3,2,2);
    });
  }
  function segment(c,x,y,u,v,color,width){
    c.strokeStyle=color;c.lineWidth=width;c.beginPath();c.moveTo(snap(x),snap(y));c.lineTo(snap(u),snap(v));c.stroke();
  }
  function drawConduit(c,x,y,u,v,{now=0,active=true,offset=0,accent=teal,
      palette:p={active:accent,flow:light,rim:steel,inactive:edge,slot:dark,glow:accent}}={}){
    const length=Math.hypot(u-x,v-y);
    if(!length)return;
    const dx=(u-x)/length,dy=(v-y)/length;
    c.save();c.imageSmoothingEnabled=false;
    if(active){c.globalAlpha=.26;segment(c,x,y,u,v,p.glow,12);c.globalAlpha=1;}
    segment(c,x,y,u,v,p.rim,8);segment(c,x,y,u,v,ink,6);
    segment(c,x,y,u,v,active?p.active:p.inactive,active?4:3);
    const step=active?24:14,phase=active?now*.045:0;
    for(let d=((phase-offset)%step+step)%step;d<length;d+=step){
      const tipX=x+dx*d,tipY=y+dy*d,back=Math.min(4,d);
      if(active){
        for(const side of [-1,1]){
          segment(c,tipX-dx*back-side*dy*2,tipY-dy*back+side*dx*2,tipX,tipY,p.flow,2);
        }
      }else segment(c,tipX-dy,tipY+dx,tipX+dy,tipY-dx,p.slot,2);
    }
    c.restore();
  }
  function propKind(item,scene){
    const descriptor=item.kind||item.style;
    const silhouette=item.shape||item.visualStyle;
    if(['planter','coral','barrel','crate','relay','barrier'].includes(silhouette))return silhouette;
    const name=[silhouette,item.name,item.role,descriptor?.name,typeof descriptor==='string'?descriptor:''].join(' ');
    if(/planter|plant|fern|tree|foliage/i.test(name))return 'planter';
    if(/coral|reef|anemone/i.test(name))return 'coral';
    if(/barrel|cask|drum/i.test(name))return 'barrel';
    if(/crate|freight/i.test(name))return 'crate';
    if(/relay|server|pylon|console/i.test(name))return 'relay';
    if(/barrier|bulkhead|barricade/i.test(name))return 'barrier';
    return {conservatory:'planter',abyssal_reef:'coral',noir_street:'barrel',industrial_lab:'barrier'}[scene]||'relay';
  }
  function avatarStyle(config={}){
    const scene=config.environment?.sceneType,art=config.titleScreen?.artStyle;
    const setting=[config.theme?.title,config.theme?.setting,config.theme?.environment?.setting_name].join(' ');
    if(scene==='noir_street'||art==='noir_brass'||/detective|noir|victorian|speakeasy|1920s|historical/i.test(setting))return 'detective';
    if(scene==='conservatory'||art==='botanical_parchment'||/botanic|garden|orchard|greenhouse/i.test(setting))return 'naturalist';
    if(scene==='abyssal_reef'||art==='abyssal_neon'||/underwater|aquatic|subsea|ocean|reef/i.test(setting))return 'diver';
    if(/classroom|library|bakery|neighborhood|office|market/i.test(setting))return 'civilian';
    return scene==='space_observatory'?'orbital':'technician';
  }
  function drawTether(c,x,y,u,v,style,accent){
    const rope=style==='detective'||style==='naturalist';
    c.save();c.strokeStyle=rope?'#d5b27d':accent;c.globalAlpha=rope ? .8 : .65;c.lineWidth=2;
    c.beginPath();c.moveTo(x,y);
    if(rope)c.lineTo((x+u)/2,(y+v)/2+4);
    c.lineTo(u,v);c.stroke();c.restore();
  }
  function drawHandlerAvatar(c,x,y,options={}){
    const {accent=options.environment?.palette?.accentGlow||options.theme?.palette?.team0||teal,
      now=0,facing=1,moving=false,style=avatarStyle(options)}=options;
    sprite(c,x,y,()=>{
      shadow(c,21);c.scale(facing<0?-1:1,1);
      const step=moving?snap(2*Math.sin(now*.011)):0;
      c.translate(0,moving?-Math.abs(step):snap(Math.sin(now*.003)));
      character(c,style,accent,step);
    });
  }
  function character(c,style,accent,step,coat){
    for(const side of [-1,1]){
      rect(c,ink,side*4-3,-7+side*step,7,8);rect(c,steel,side*4-2,-6+side*step,4,4);
      rect(c,edge,side*4-2,-2+side*step,6,2);
    }
    if(style!=='orbital'){
      const period=style==='detective',field=style==='naturalist',cloth=coat||(period?'#907255':field?'#79845b':'#4e7380');
      plate(c,-8,-23,16,17,cloth);plate(c,-6,-34,13,13,'#c39372');
      rect(c,ink,3,-30,2,2);
      if(period){
        facet(c,cloth,[[-8,-20],[6,-20],[12,-4],[-12,-4]]);
        plate(c,-8,-39,13,8,'#664c3e');rect(c,ink,-13,-33,25,3);
        rect(c,accent,-2,-19,3,3);plate(c,9,-14,6,9,copper,'#ffd984');
      }else if(field){
        plate(c,-7,-38,14,7,'#c6b178');rect(c,dark,-10,-32,24,3);
        segment(c,-6,-22,7,-9,'#574434',3);plate(c,4,-14,9,9,'#ac8454');
        rect(c,accent,-6,-17,4,4);
      }else if(style==='diver'){
        plate(c,-12,-23,6,16,steel);rect(c,accent,-11,-21,3,11);
        plate(c,-6,-31,14,6,dark,accent);rect(c,light,1,-30,4,2);
        segment(c,7,-26,9,-20,copper,2);
        for(const x of [-6,2])facet(c,accent,[[x,-3],[x+4,-3],[x+9,1],[x,1]]);
      }else if(style==='civilian'){
        rect(c,dark,-6,-34,12,4);rect(c,dark,-6,-31,3,4);
        rect(c,accent,-6,-22,12,4);rect(c,light,2,-15,4,4);
      }else{
        rect(c,ink,-8,-33,15,3);plate(c,-9,-31,4,8,steel);
        for(const dx of [-3,3])plate(c,dx,-31,5,4,accent);
        rect(c,light,-5,-17,4,4);rect(c,dark,2,-13,5,4);
      }
      return;
    }
    plate(c,-10,-22,19,17,steel);rect(c,accent,-7,-18,13,3);
    for(const dx of [-9,5]){plate(c,dx,-20,5,12,dark,edge);rect(c,light,dx+1,-17,3,2);}
    plate(c,-8,-10,15,5,dark,copper);rect(c,light,-1,-9,3,2);
    rect(c,dark,-12,-20,5,11);rect(c,light,-11,-14,4,3);rect(c,amber,3,-12,4,4);
    plate(c,-10,-34,20,15,steel);
    rect(c,ink,-5,-30,16,7);rect(c,accent,-4,-29,13,4);rect(c,light,3,-29,4,2);
    rect(c,edge,-9,-34,18,3);rect(c,ink,6,-31,7,2);
  }
  function drawBayTally(c,x,y,count,age,accent){
    const box={x:snap(x)-17,y:snap(y)-98,width:34,height:14};
    c.save();rect(c,ink,box.x,box.y,34,14);rect(c,accent,box.x+2,box.y+2,3,10);
    c.fillStyle=light;c.textAlign='center';c.font='bold 11px monospace';c.fillText(String(count),x+2,box.y+11);
    if(age>=0 && age<420){
      const radius=16*(1-age/420)+2;
      c.strokeStyle=accent;c.lineWidth=2;c.beginPath();c.arc(x,y-18,radius,0,2*Math.PI);c.stroke();
    }
    c.restore();return box;
  }
  function calibrationFraction(state,progress){
    const target=(state.cutoff-state.min)/(state.max-state.min||1);
    const start=target<.5?1:0;
    return state.evaluated?start+(target-start)*progress:target;
  }
  function drawCalibration(c,w,h,state,progress,now,accent,occupied,bounds){
    const span=state.max-state.min||1;
    const position=value=>w*(.08+.84*(value-state.min)/span);
    c.save();
    if(state.evaluated){
      const x=w*(.08+.84*calibrationFraction(state,progress));
      segment(c,x,h*.06,x,h*.93,accent,2);
    }
    const colors={'ALERT · HIT':'#62df9d','FALSE ALARM':'#edb456',CLEARED:'#92cbd5',MISSED:'#f2637b'};
    state.candidates.forEach(({score,status},i)=>{
      const x=position(score),y=h*(.25+.49*(i%4)/3);
      const result=state.evaluated&&progress>=1;
      const color=result?colors[status]:accent;
      plate(c,x-7,y-6,14,12,dark,color);
      if(result){
        c.strokeStyle=color;c.lineWidth=2;c.beginPath();c.arc(x,y,10+(status==='MISSED'?2*Math.sin(now*.009):0),0,Math.PI*2);c.stroke();
      }
      drawWorldLabel(c,x,y+10,result?score+' · '+status:String(score),bounds,occupied);
    });
    c.restore();
  }
  function drawSignalPulse(c,x,y,{dx=1,dy=0,band=0,dirty=false,accent=teal,now=0}={}){
    sprite(c,x,y,()=>{
      const len=Math.hypot(dx,dy)||1;
      for(let i=4;i>0;i--){c.globalAlpha=1-i*.18;rect(c,accent,-dx/len*i*5-2,-dy/len*i*5-2,6-i,4);}
      c.globalAlpha=1;plate(c,-11,-8,22,16,dark,accent);
      wave(c,-8,0,16,3,band,dirty,now,dirty?amber:accent);
    });
  }
  // Rasterize sloping facets as pixel rows, including the outline. No antialiased diagonals.
  function facet(c,color,vertices){
    const ys=vertices.map(p=>p[1]);
    for(let y=Math.min(...ys);y<Math.max(...ys);y++){
      const cuts=[];
      vertices.forEach(([x1,y1],i)=>{
        const [x2,y2]=vertices[(i+1)%vertices.length],scan=y+.5;
        if(scan>=Math.min(y1,y2)&&scan<Math.max(y1,y2))cuts.push(x1+(scan-y1)*(x2-x1)/(y2-y1));
      });
      cuts.sort((a,b)=>a-b);
      for(let i=0;i+1<cuts.length;i+=2)rect(c,color,Math.round(cuts[i]),y,Math.round(cuts[i+1])-Math.round(cuts[i]),1);
    }
  }
  const forms={organic:'branched',construct:'legged',creature:'domed',artifact:'crystalline',console:'spire'};
  function inferCategory(name,scene){
    if(/plant|fern|flower|fruit|tree|leaf|sap|vine|coral|orchid/i.test(name))return 'organic';
    if(/robot|autom|clockwork|mimic|drone|gear|android/i.test(name))return 'construct';
    if(/fish|jelly|moth|beetle|whale|ray|squid|wolf|fox|bird/i.test(name))return 'creature';
    if(/desk|terminal|pylon|console|relay/i.test(name))return 'console';
    if(/page|sample|crystal|document|relic|core|report|record/i.test(name))return 'artifact';
    return ({conservatory:'organic',abyssal_reef:'creature',industrial_lab:'construct'})[scene]||'artifact';
  }
  function visualFor(config,slot){
    const theme=config.theme||{},env=config.environment||{},palette=env.palette||{};
    const name=theme.options?.[slot]||Object.values(theme.classLabels||{})[slot]||theme.title||'';
    const role=env.fixtures?.choice;
    const functional={document:['artifact','vessel'],'verdict-tray':['artifact','vessel'],weight:['construct','crystalline'],
      dial:['artifact','domed'],neighbor:['creature','legged']}[role];
    const identity=functional?{category:functional[0],silhouette:functional[1],accessoryType:slot%2?'band':'none'}:{};
    return {...identity,name,characterStyle:avatarStyle(config),sceneType:env.sceneType,primaryColor:theme.palette?.['team'+slot%2]||(slot%2?'#c89063':'#62a6a0'),
      secondaryColor:palette.horizonSecondary||'#35475b',accentColor:palette.accentGlow||'#ffe4a4',
      ...env.entities?.[slot],...theme['class'+slot]};
  }
  const pixels=new Map();
  function body(c,s,now){
    if(typeof document==='undefined'){paintBody(c,s,now);return;}
    const frame=Math.floor(now/180)%4;
    const key=JSON.stringify([s.name,s.sceneType,s.characterStyle,s.category,s.silhouette,s.shape,s.primaryColor,
      s.secondaryColor,s.accentColor,s.accent,s.hasGlow,s.accessoryType,frame]);
    let tile=pixels.get(key);
    if(!tile){
      tile=document.createElement('canvas');tile.width=52;tile.height=54;
      const brush=tile.getContext('2d');brush.save();brush.imageSmoothingEnabled=false;brush.translate(26,46);
      paintBody(brush,s,frame*180);brush.restore();
      if(pixels.size>=192)pixels.delete(pixels.keys().next().value);
      pixels.set(key,tile);
    }
    c.drawImage(tile,-26,-46);
  }
  function paintBody(c,s,now){
    const category=s.category||inferCategory(s.name||'',s.sceneType);
    const inferred=/crew|worker|ranger|pilot|officer|suspect|agent|botanist|diver|detective|sailor/i.test(s.name)?'biped':
      /document|report|record|page/i.test(s.name)?'vessel':null;
    const form=s.silhouette||({leaf:'branched',orb:'domed',cube:'legged',page:'vessel',fin:'domed'})[s.shape]||inferred||forms[category];
    const base=s.primaryColor||({organic:'#659968',construct:'#7c9aaa',creature:'#b77798',artifact:'#9d86bb',console:'#808fb3'})[category];
    const shade=s.secondaryColor||'#354659',shine=s.accentColor||s.accent||teal;
    function leaf(x,y,dx,dy,breadth){
      const mid=[x+snap(dx*.53),y+snap(dy*.53)],tip=[x+dx,y+dy];
      facet(c,ink,[[x-2,y+2],[mid[0]-breadth,mid[1]-2],tip,[mid[0]+breadth,mid[1]+4],[x+2,y+2]]);
      facet(c,base,[[x,y],[mid[0]-breadth+2,mid[1]],tip,[mid[0]+breadth-2,mid[1]+2]]);
      facet(c,shine,[[x,y-1],[mid[0]-1,mid[1]-2],tip,[mid[0]+1,mid[1]]]);
    }
    const style=s.characterStyle||avatarStyle({environment:{sceneType:s.sceneType}});
    if(form==='branched'){
      plate(c,-8,-9,16,12,shade,base);
      for(const [x,y,dx,dy,b] of [[0,-8,-16,-10,4],[1,-9,16,-15,5],[0,-13,-11,-18,5],[1,-14,9,-22,5],[-1,-10,-2,-30,4]])leaf(x,y,dx,dy,b);
    }else if(form==='biped' && style!=='orbital'){
      character(c,style,shine,0,base);
      return;
    }else if(form==='legged' && ['diver','detective','naturalist'].includes(style)){
      for(const x of [-12,-5,6,12])facet(c,shade,[[x,-13],[x+3,-13],[x+5,1],[x,1]]);
      facet(c,base,[[-17,-16],[-12,-24],[5,-24],[12,-18],[10,-8],[-10,-8]]);
      facet(c,base,[[5,-18],[9,-30],[12,-26],[17,-30],[19,-18],[15,-13],[8,-13]]);
      rect(c,ink,14,-22,2,2);
    }else if(form==='legged'||form==='biped'){
      for(const side of [-1,1]){
        const hip=side*8,knee=side*(form==='legged'?17:8);
        facet(c,ink,[[hip-3,-15],[hip+4,-15],[knee+3,-7],[knee+2,1],[knee-5,1],[knee-3,-6]]);
        plate(c,knee-4,-9,8,7,shade,base);rect(c,shine,knee-2,-7,2,2);plate(c,knee-5,-2,10,5,base);
        if(form==='legged')plate(c,side*5-3,-5,6,6,shade);
      }
      if(form==='biped'){
        plate(c,-5,-28,11,9,shade,base);
        for(const side of [-1,1]){
          plate(c,side*13-4,-23,8,12,shade,base);
          plate(c,side*14-3,-14,7,7,base,shine);
        }
      }
      plate(c,-12,-23,25,14,base,shine);
      plate(c,form==='biped'?-8:-12,form==='biped'?-37:-30,form==='biped'?18:26,12,base,light);
      rect(c,ink,-6,form==='biped'?-33:-27,16,5);rect(c,shine,-3,form==='biped'?-32:-26,11,2);
    }else if(form==='domed'){
      for(const x of [-11,-5,2,8]){rect(c,ink,x,-13,5,14);rect(c,base,x+1,-11,2,9+snap(Math.sin(now*.004+x)*2));}
      facet(c,ink,[[-18,-13],[-15,-24],[-6,-31],[5,-32],[15,-25],[19,-14],[11,-9],[-9,-9]]);
      facet(c,shade,[[-15,-14],[-13,-23],[-5,-29],[6,-29],[13,-23],[16,-15],[8,-11],[-9,-11]]);
      facet(c,base,[[-14,-16],[-10,-24],[-4,-28],[5,-28],[13,-19],[8,-15]]);
      rect(c,light,-7,-25,7,2);
    }else if(form==='crystalline'||form==='spire'){
      plate(c,-13,-5,27,8,shade,base);
      const facets=form==='spire'?[[0,-39,10]]:[[-10,-22,6],[9,-29,7],[0,-38,9]];
      for(const [x,y,w] of facets){
        facet(c,ink,[[x-w,-9],[x-w,y+11],[x,y],[x+w,y+10],[x+w,-9],[x,-3]]);
        facet(c,base,[[x-w+2,-10],[x-w+2,y+12],[x,y+3],[x+1,-6]]);
        facet(c,shade,[[x,y+3],[x+w-2,y+11],[x+w-2,-10],[x+1,-6]]);
        rect(c,shine,x-2,y+8,2,10);
      }
    }else{
      facet(c,ink,[[-10,-31],[10,-31],[10,-24],[16,-17],[14,-4],[8,1],[-9,1],[-15,-5],[-16,-16],[-9,-24]]);
      facet(c,base,[[-8,-25],[7,-25],[13,-16],[11,-5],[6,-2],[-8,-2],[-13,-7],[-13,-16]]);
      facet(c,shade,[[7,-24],[13,-16],[11,-5],[6,-2],[3,-4],[8,-13]]);
      plate(c,-11,-32,22,7,shade,shine);rect(c,light,-9,-17,3,7);
    }
    // Material details are independent of the silhouette.
    if(category==='construct'){plate(c,-6,-18,14,7,shade);for(const x of [-3,1,5])rect(c,shine,x,-16,2,3);}
    if(category==='organic'){for(const [x,y] of [[-8,-19],[5,-24],[-1,-31]]){rect(c,shade,x-2,y-1,5,5);rect(c,shine,x-1,y-1,3,3);}}
    if(category==='creature'){rect(c,ink,2,-19,8,6);rect(c,light,3,-19,5,4);rect(c,shade,6,-18,2,3);}
    if(category==='artifact'){facet(c,shine,[[-5,-15],[0,-20],[5,-15],[0,-10]]);rect(c,light,-1,-17,2,3);}
    if(category==='console'){plate(c,-11,-23,23,13,dark,base);wave(c,-8,-17,16,2,0,false,now,shine);}
    if(s.accessoryType==='antenna'){rect(c,ink,8,-38,3,14);plate(c,6,-40,7,6,shine);}
    else if(s.accessoryType==='crest'){leaf(0,-23,-8,-14,4);}
    else if(s.accessoryType==='band'){plate(c,-12,-12,25,6,shade,shine);}
    if(s.hasGlow)beacon(c,2,-19,shine,now);
  }
  function drawProceduralEntity(c,x,y,s={}){
    sprite(c,x,y,()=>{
      const ratio=(s.size||38)/38;c.scale(ratio,ratio);
      shadow(c,30);body(c,s,s.now||0);
    });
  }
  function drawProceduralProp(c,x,y,s={}){
    const item=s.item||s,kind=propKind(item,s.sceneType);
    const silhouette=forms[item.category]||({planter:'branched',coral:'branched',barrel:'vessel',crate:'vessel',relay:'spire',barrier:'domed'})[kind];
    const category=({planter:'organic',coral:'organic',barrel:'artifact',crate:'construct',relay:'console',barrier:'construct'})[kind];
    sprite(c,x,y,()=>{
      shadow(c,34);
      if(s.image){c.drawImage(s.image,-18,-32,36,36);return;}
      if(kind==='crate'&&!item.silhouette&&!item.category){
        plate(c,-17,-23,34,26,item.primaryColor||'#907658',s.accent);
        facet(c,dark,[[-16,-21],[-9,-27],[15,-27],[17,-23],[10,-19],[-16,-19]]);
        rect(c,edge,-10,-25,23,2);
        for(const hx of [-14,8]){
          plate(c,hx,-20,6,22,dark,edge);
          rect(c,light,hx+2,-17,2,2);rect(c,copper,hx+2,-3,2,2);
        }
        for(const hy of [-16,-9])rect(c,'#332b32',-8,hy,16,2);
        plate(c,-4,-14,8,7,steel,light);rect(c,item.accentColor||s.accent||amber,-2,-12,4,2);
      }else body(c,{category,silhouette,primaryColor:s.palette?.horizonPrimary,secondaryColor:s.palette?.horizonSecondary,hasGlow:kind==='coral',
        accentColor:s.accent||s.palette?.accentGlow,...item},s.now||0);
      if(kind==='planter'||kind==='coral')plate(c,-14,-6,29,9,item.primaryColor||steel,s.accent);
    });
  }
  function drawChoice(c,x,y,{role,name,accent=teal,shape:form,visualStyle,now=0,side=0,icon,entity={}}){
    sprite(c,x,y,()=>{
      shadow(c,36);housing(c,form,visualStyle,accent);
      if(role==='dial'){
        plate(c,-16,-10,32,15,steel);
        shape(c,ink,[[-13,-10],[-10,-23],[1,-29],[12,-21],[14,-11]]);
        shape(c,accent,[[-9,-12],[-6,-20],[1,-24],[9,-19],[10,-12]]);
        segment(c,0,-13,side?7:-6,-20,dark,3);
      }else if(role==='document'||role==='verdict-tray'){
        plate(c,-18,-8,36,13,steel);
        const lift=role==='document'?10:0;
        for(let i=0;i<3;i++)plate(c,-12+i,-11-lift-i*2,23,11+lift,i===2?light:edge);
        for(let i=0;i<3;i++)rect(c,dark,-7,-14-lift+i*3,14-i*3,1);
      }else if(role==='weight'){
        for(let i=0;i<3;i++)plate(c,-18+i*12,-10-i*5,11,15+i*5,i===1?accent:steel);
      }else if(role==='neighbor'){
        plate(c,-11,-4,22,8,steel);
        rect(c,edge,-2,-28,4,24);shape(c,accent,[[2,-29],[16,-24],[2,-18]]);
      }else if(role==='class-bay'){
        plate(c,-23,-7,46,13,dark,accent);
        for(const dx of [-21,16])plate(c,dx,-21,6,19,steel);
        if(icon){
          const h=icon.naturalHeight,w=icon.naturalWidth>=2*h?h:icon.naturalWidth;
          const scale=Math.min(37/w,38/h);
          c.drawImage(icon,0,0,w,h,-w*scale/2,-4-h*scale,w*scale,h*scale);
        }else{c.save();c.translate(0,-4);body(c,{name,accent,...entity},now);c.restore();}
      }
      if(form==='round'||form==='orb')beacon(c,14,-17,accent,now);
      if(visualStyle==='striped'||form==='stack')for(let i=0;i<3;i++)rect(c,accent,-11+i*7,1,4,2);
    });
  }

  function drawWorldLabel(c,x,y,label,bounds,occupied=[],maxWidth=Infinity){
    const text=String(label??'').trim().replace(/\s+/g,' ');
    const left=Math.ceil(bounds.x||0),top=Math.ceil(bounds.y||0),right=Math.floor((bounds.x||0)+bounds.width);
    const bottom=Math.floor((bounds.y||0)+bounds.height),available=right-left;
    if(!text||available<12||bottom-top<13)return null;
    c.save();c.imageSmoothingEnabled=false;c.textAlign='center';c.textBaseline='middle';
    let font=11;c.font='bold 11px monospace';
    const measure=line=>c.measureText(line).width;
    const preferred=Math.min(available,Math.max(64,maxWidth));
    let lines=[text];
    if(measure(text)+10>preferred){
      const words=text.split(' ');
      let best=Infinity;
      for(let i=1;i<words.length;i++){
        const candidate=[words.slice(0,i).join(' '),words.slice(i).join(' ')];
        const longest=Math.max(...candidate.map(measure));
        if(longest<best){lines=candidate;best=longest;}
      }
    }
    if(lines.length*13+3>bottom-top)lines=[text];
    if(Math.max(...lines.map(measure))+10>available){font=10;c.font='bold 10px monospace';}
    const lineHeight=font+1,height=Math.min(bottom-top,lines.length*lineHeight+3);
    const width=Math.min(available,Math.ceil(Math.max(...lines.map(measure)))+10);
    function candidate(cx,cy){
      return {x:clamp(snap(cx-width/2),left,right-width),y:clamp(snap(cy),top,bottom-height),width,height};
    }
    function* positions(){
      yield [x,y];yield [x+width/2+23,y-16];yield [x-width/2-23,y-16];yield [x,y-58];
      for(let offset=height;offset<bounds.height;offset+=height){
        yield [x,y+offset];yield [x,y-offset];yield [x+width/2+23,y+offset];yield [x-width/2-23,y+offset];
      }
    }
    let box,least=Infinity;
    function consider(cx,cy){
      const b=candidate(cx,cy);
      const overlap=occupied.reduce((area,o)=>area+
        Math.max(0,Math.min(b.x+width,o.x+o.width+1)-Math.max(b.x,o.x-1))*
        Math.max(0,Math.min(b.y+height,o.y+o.height+1)-Math.max(b.y,o.y-1)),0);
      if(overlap<least){box=b;least=overlap;}
    }
    for(const [cx,cy] of positions()){consider(cx,cy);if(!least)break;}
    for(let cy=top;least&&cy<=bottom-height;cy+=lineHeight)
      for(let cx=left+width/2;least&&cx<=right-width/2;cx+=12)consider(cx,cy);
    rect(c,'#101b29e8',box.x+2,box.y,width-4,height);
    rect(c,'#101b29e8',box.x,box.y+2,width,height-4);
    c.fillStyle='#eff6eb';
    lines.forEach((line,i)=>c.fillText(line,snap(box.x+width/2),box.y+2+font/2+i*lineHeight,width-10));
    occupied.push(box);c.restore();return box;
  }
  return {calibrationFraction,drawBayTally,drawCalibration,avatarStyle,drawTether,drawChoice,drawTerminalConsole,drawEmitterTower,drawScannerPad,drawControlStation,drawSwitchPad,drawFilterNode,drawGroundSink,
    artScale,footprint,visualFor,drawProceduralProp,drawPropObstacle:drawProceduralProp,drawHandlerAvatar,drawSignalPulse,drawProceduralEntity,drawSpecimenFallback:drawProceduralEntity,drawWorldLabel,drawConduit};
})();
if(typeof module!=='undefined')module.exports=ProceduralSprites;
