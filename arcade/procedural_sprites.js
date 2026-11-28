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
  function sprite(c,x,y,draw){
    c.save();c.imageSmoothingEnabled=false;c.translate(snap(x),snap(y));draw();c.restore();
  }
  function plate(c,x,y,w,h,color,highlight=edge){
    rect(c,ink,x+2,y,w-4,h);rect(c,ink,x,y+2,w,h-4);
    rect(c,color,x+2,y+2,w-4,h-4);
    rect(c,highlight,x+3,y+1,w-6,2);rect(c,highlight,x+1,y+3,2,h-7);
    rect(c,dark,x+3,y+h-4,w-6,2);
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
  function drawTerminalConsole(c,x,y,{accent=teal,now=0,band,side=0,active=false,icon}={}){
    sprite(c,x,y,()=>{
      shadow(c,42);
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
          c.drawImage(icon,0,0,frame,frame,-10,-23,10,9);
        }else glyph(c,side%2?['.#.','###','.#.']:['###','#.#','###'],-8,-21,accent);
        rect(c,steel,-2,-20,10,2);rect(c,accent,-2,-20,active?10:5,2);
        rect(c,edge,-2,-17,6,1);
      }
      rect(c,ink,-15,-8,19,4);for(let i=0;i<4;i++)rect(c,edge,-13+i*4,-7,2,1);
      led(c,8,-7,accent,now);rect(c,steel,17,-20,3,13);
      beacon(c,18,-21,active?light:accent,now);
    });
  }
  function drawEmitterTower(c,x,y,{accent=teal,now=0}={}){
    sprite(c,x,y,()=>{
      shadow(c,32);plate(c,-18,-7,36,12,steel);
      plate(c,-12,-16,24,13,dark);plate(c,-8,-24,16,12,steel);
      rect(c,ink,-3,-36,6,16);rect(c,edge,-1,-36,2,16);
      for(const [span,top] of [[16,-24],[12,-29],[8,-33]]){
        rect(c,steel,-span/2,top,span,3);rect(c,light,-span/2,top,span-2,1);
      }
      for(let i=0;i<3;i++)rect(c,accent,-7+i*5,-11,3,2);
      beacon(c,0,-37,accent,now);
    });
  }
  function drawScannerPad(c,x,y,{accent=teal,now=0,active=false}={}){
    sprite(c,x,y,()=>{
      shadow(c,42);plate(c,-23,-12,46,17,steel);
      plate(c,-18,-10,36,11,dark,ink);
      for(const sx of [-1,1])for(const top of [-13,-2]){
        const left=sx<0?-22:15;
        rect(c,accent,left,top,7,2);rect(c,edge,left+(sx<0?0:5),top,2,4);
      }
      for(const dx of [-20,18])rect(c,light,dx,1,2,2);
      rect(c,active?light:accent,-14,-8+Math.floor(now/110)%6,28,2);
    });
  }
  function drawControlStation(c,x,y,{accent=teal,now=0,kind='desk',value=.5}={}){
    sprite(c,x,y,()=>{
      shadow(c,38);plate(c,-16,-12,32,16,dark);
      plate(c,-21,-22,42,18,steel);
      if(kind==='threshold'){
        plate(c,-15,-21,20,15,dark);
        const angle=-2.8+clamp(value,0,1)*2.45;
        shape(c,amber,[[-7,-12],[-4,-11],[-6+8*Math.cos(angle),-12+8*Math.sin(angle)]]);
        for(let i=0;i<3;i++)rect(c,i===2?amber:accent,9,-18+i*4,5,2);
      }else if(kind==='reward'){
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
  function switchBody(c,accent,pressed){
    shadow(c,26);plate(c,-15,-11,30,16,steel,accent);plate(c,-11,-13+pressed,22,13,dark);
  }
  function drawSwitchPad(c,x,y,{accent=teal,state=0,pressed=false,active=false}={}){
    sprite(c,x,y,()=>{
      const dy=pressed?2:0;switchBody(c,active?light:accent,dy);
      glyph(c,arrows[state]||arrows[0],-5,-12+dy,active?light:accent,2);
    });
  }
  function drawFilterNode(c,x,y,{accent=teal,state=0,pressed=false,active=false,id='FLT'}={}){
    sprite(c,x,y,()=>{
      const dy=pressed?2:0;switchBody(c,active?light:accent,dy);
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
  function drawConduit(c,x,y,u,v,{accent=teal,now=0,active=true}={}){
    c.save();c.imageSmoothingEnabled=false;
    segment(c,x,y+1,u,v+1,ink,7);segment(c,x,y,u,v,active?steel:dark,4);
    if(active){
      segment(c,x,y,u,v,accent,2);
      const count=Math.max(1,Math.ceil(Math.hypot(u-x,v-y)/50));
      for(let i=0;i<count;i++){
        const t=(i/count+now*.00032)%1;
        rect(c,light,x+(u-x)*t-1,y+(v-y)*t-1,3,2);
      }
    }
    c.restore();
  }
  const engine=typeof module==='undefined'?()=>WorldEngine:()=>require('./world_engine');
  function drawVentGrate(c,v,w,h,{accent=teal,now=0}={}){
    const {flowPoint}=engine();
    c.save();c.imageSmoothingEnabled=false;
    c.beginPath();c.moveTo(0,0);c.lineTo(snap(w),0);c.lineTo(snap(w),snap(h));c.lineTo(0,snap(h));c.clip();
    for(let i=0;i<5 && v.active;i++){
      const at=((now/1250+i/5)%1)*(v.length-.25);
      const tip=flowPoint(v,at+.25,0);
      c.globalAlpha=.3+i*.06;
      for(const sign of [-1,1]){
        const wing=flowPoint(v,at,sign*v.width/2);
        segment(c,wing.x*w,wing.y*h,tip.x*w,tip.y*h,accent,2);
      }
    }
    c.restore();
    sprite(c,v.x*w,v.y*h,()=>{
      plate(c,-15,-6,30,12,dark);rect(c,ink,-11,-3,22,6);
      for(let i=0;i<5;i++)shape(c,edge,[[-11+i*4,2],[-9+i*4,-3],[-7+i*4,-3],[-9+i*4,2]]);
      const tip=flowPoint(v,1,0);
      const direction=Math.atan2((tip.y-v.y)*h,(tip.x-v.x)*w);
      const nx=Math.cos(direction),ny=Math.sin(direction);
      shape(c,v.active?accent:amber,[[nx*14,ny*6],[nx*9-ny*3,ny*2+nx*3],[nx*9+ny*3,ny*2-nx*3]]);
    });
  }
  function propKind(item,scene){
    const descriptor=item.kind||item.style;
    const name=[item.name,item.role,descriptor?.name,typeof descriptor==='string'?descriptor:''].join(' ');
    if(/planter|plant|fern|tree|foliage/i.test(name))return 'planter';
    if(/coral|reef|anemone/i.test(name))return 'coral';
    if(/barrel|cask|drum/i.test(name))return 'barrel';
    if(/crate|freight/i.test(name) && scene==='noir_street')return 'crate';
    if(/relay|server|pylon|console/i.test(name))return 'relay';
    if(/barrier|bulkhead|barricade/i.test(name))return 'barrier';
    return {conservatory:'planter',abyssal_reef:'coral',noir_street:'barrel',industrial_lab:'barrier'}[scene]||'relay';
  }
  function drawPropObstacle(c,x,y,{item={},sceneType,accent=teal,now=0,image}={}){
    sprite(c,x,y,()=>{
      shadow(c,28);
      if(image){c.drawImage(image,-18,-32,36,36);return;}
      const kind=propKind(item,sceneType),color=item.primaryColor||steel;
      if(kind==='planter'||kind==='coral'){
        plate(c,-15,-9,30,13,color);
        for(const [dx,len] of [[-10,9],[-5,18],[1,13],[6,19],[10,10]]){
          const stem=kind==='coral'?'#c37475':'#468767',tip=kind==='coral'?'#ffc49c':'#98d695';
          rect(c,stem,dx,-8-len,3,len);
          if(kind==='coral'){rect(c,stem,dx-3,-8-len*.6,5,3);rect(c,tip,dx-3,-10-len*.6,2,3);}
          else shape(c,tip,[[dx,-9-len/2],[dx-5,-12-len],[dx+1,-10-len]]);
          rect(c,tip,dx,-9-len,2,2);
        }
      }else if(kind==='barrel'){
        plate(c,-12,-22,24,26,'#87593e','#cb9365');
        rect(c,'#ad7551',-6,-18,3,18);rect(c,'#503e38',6,-18,2,18);
        for(const y of [-17,-3]){rect(c,dark,-13,y,26,4);rect(c,edge,-12,y,23,1);}
      }else if(kind==='crate'){
        plate(c,-15,-18,30,21,'#735a47','#bb9163');
        rect(c,dark,-10,-13,20,11);
        shape(c,copper,[[-10,-4],[6,-14],[11,-14],[-7,-2]]);
        for(const x of [-12,10])rect(c,light,x,-15,2,2);
      }else if(kind==='relay'){
        plate(c,-14,-5,28,10,dark);plate(c,-10,-30,20,28,color);
        for(let i=0;i<3;i++){rect(c,ink,-7,-24+i*6,14,4);led(c,-5,-23+i*6,accent,now+i*200);}
      }else{
        plate(c,-20,-12,40,16,color);
        for(let i=0;i<4;i++)shape(c,amber,[[-16+i*8,-8],[-12+i*8,-8],[-15+i*8,-3],[-19+i*8,-3]]);
        rect(c,edge,-18,1,7,3);rect(c,edge,11,1,7,3);
      }
    });
  }
  function drawHandlerAvatar(c,x,y,{accent=teal,now=0,facing=1,moving=false,style='technician'}={}){
    sprite(c,x,y,()=>{
      shadow(c,21);c.scale(facing<0?-1:1,1);
      const step=moving?snap(2*Math.sin(now*.011)):0;
      c.translate(0,moving?-Math.abs(step):snap(Math.sin(now*.003)));
      for(const side of [-1,1]){
        rect(c,ink,side*4-3,-7+side*step,7,8);rect(c,steel,side*4-2,-6+side*step,4,4);
        rect(c,edge,side*4-2,-2+side*step,6,2);
      }
      plate(c,-10,-22,19,17,steel);rect(c,accent,-7,-18,13,3);
      rect(c,dark,-12,-20,5,11);rect(c,light,-11,-14,4,3);rect(c,amber,3,-12,4,4);
      plate(c,-10,-34,20,15,style==='detective'?'#957457':steel);
      rect(c,ink,-5,-30,16,7);rect(c,accent,-4,-29,13,4);rect(c,light,3,-29,4,2);
      rect(c,style==='ranger'?'#b99b58':edge,-9,-34,18,3);rect(c,ink,6,-31,7,2);
    });
  }
  function drawSignalPulse(c,x,y,{dx=1,dy=0,band=0,dirty=false,accent=teal,now=0}={}){
    sprite(c,x,y,()=>{
      const len=Math.hypot(dx,dy)||1;
      for(let i=4;i>0;i--){c.globalAlpha=1-i*.18;rect(c,accent,-dx/len*i*5-2,-dy/len*i*5-2,6-i,4);}
      c.globalAlpha=1;plate(c,-11,-8,22,16,dark,accent);
      wave(c,-8,0,16,3,band,dirty,now,dirty?amber:accent);
    });
  }
  function drawSpecimenFallback(c,x,y,{name='',sceneType,archetype,accent=teal,now=0,size=30}={}){
    sprite(c,x,y,()=>{
      const scale=Math.max(.3,size/30);c.scale(scale,scale);c.translate(0,snap(Math.sin(now*.004)));
      if(/\b(crew|pilot|technician|ranger|scientist|courier|worker)s?\b/i.test(name)){
        c.scale(.78,.78);drawHandlerAvatar(c,0,0,{accent,now});return;
      }
      const kind=/fern|plant|flower|sapling|fruit|apple|pear/i.test(name)?'plant':
        /mimic|bot|android|clockwork|drone/i.test(name)?'bot':
        /fish|marine|jelly|squid|ray|whale/i.test(name)?'marine':
        /document|report|record|page|memo/i.test(name)||['audit','retrieval'].includes(archetype)?'document':
        /core|data|chip|sample/i.test(name)?'core':({conservatory:'plant',abyssal_reef:'marine'}[sceneType]||'core');
      if(kind==='plant'){
        plate(c,-7,-7,14,8,copper);rect(c,'#51876b',-1,-22,3,16);
        for(const [dx,dy] of [[-9,-22],[2,-26],[-11,-16],[3,-19]]){
          shape(c,dx<0?'#6ba56f':'#95d77c',[[dx,dy],[dx+7,dy+2],[dx+7,dy+7],[dx+2,dy+5]]);
        }
      }else if(kind==='bot'){
        rect(c,steel,-7,-5,4,5);rect(c,steel,4,-5,4,5);plate(c,-11,-16,22,13,steel);
        plate(c,-9,-25,19,12,copper);rect(c,ink,-6,-21,14,4);rect(c,accent,-3,-20,4,2);
        rect(c,amber,5,-28,2,4);rect(c,accent,-4,-11,7,3);
      }else if(kind==='marine'){
        for(let i=0;i<5;i++)rect(c,i%2?accent:edge,-9+i*4,-12,2,8+snap(2*Math.sin(i+now*.006)));
        shape(c,accent,[[-12,-12],[-11,-19],[-6,-24],[3,-25],[10,-20],[12,-12],[8,-9],[-7,-9]]);
        rect(c,light,-7,-20,6,2);rect(c,ink,3,-16,2,2);
      }else if(kind==='document'){
        plate(c,-9,-25,20,26,'#b89970');rect(c,'#f3e3b5',-6,-22,14,19);
        rect(c,steel,-4,-19,8,2);rect(c,steel,-4,-15,10,1);rect(c,steel,-4,-12,6,1);rect(c,copper,2,-9,4,4);
      }else{
        plate(c,-10,-21,20,22,steel);plate(c,-7,-18,14,14,dark);
        glyph(c,['..#..','.###.','#####','.###.','..#..'],-5,-17,accent,2);
        for(let i=0;i<4;i++)rect(c,amber,-8+i*5,-2,2,3);
      }
    });
  }
  // Try below the anchor first, then beside it. Occupied rectangles contain
  // machine footprints and badges already placed during this frame.
  function drawWorldLabel(c,x,y,label,bounds,occupied=[],maxWidth=140){
    c.save();c.imageSmoothingEnabled=false;c.font='bold 11px monospace';c.textAlign='center';c.textBaseline='middle';
    const left=Math.ceil(bounds.x||0),top=Math.ceil(bounds.y||0),right=Math.floor((bounds.x||0)+bounds.width);
    const bottom=Math.floor((bounds.y||0)+bounds.height),height=15,limit=Math.min(maxWidth,right-left);
    let text=String(label??'').split(' — ')[0].replace(/\s+/g,' ').trim();
    const fits=value=>value.length<=22 && c.measureText(value).width+10<=limit;
    if(!fits(text)){
      // Keep the identifying suffix of names such as "Deep Sky Signal Array Alpha".
      const words=text.split(' '),tail=words.length>1?' '+words.pop():'';
      let head=words.join(' '),suffix=fits('…'+tail)?tail:'';
      while(head && !fits(head+'…'+suffix))head=head.slice(0,-1);
      text=head.trimEnd()+'…'+suffix;
    }
    if(!text || !fits(text) || bottom-top<height){c.restore();return null;}
    const width=Math.ceil(c.measureText(text).width)+10;
    function candidate(cx,cy){
      return {x:clamp(snap(cx-width/2),left,right-width),y:clamp(snap(cy),top,bottom-height),width,height};
    }
    function* positions(){
      yield [x,y];yield [x+width/2+23,y-16];yield [x-width/2-23,y-16];yield [x,y-58];
      for(let offset=height;offset<bounds.height;offset+=height){
        yield [x,y+offset];yield [x,y-offset];yield [x+width/2+23,y+offset];yield [x-width/2-23,y+offset];
      }
    }
    for(const [cx,cy] of positions()){
      const b=candidate(cx,cy);
      if(occupied.some(o=>b.x<o.x+o.width+1 && b.x+b.width+1>o.x && b.y<o.y+o.height+1 && b.y+b.height+1>o.y))continue;
      rect(c,'#101b29e8',b.x+2,b.y,width-4,height);
      rect(c,'#101b29e8',b.x,b.y+2,width,height-4);
      c.fillStyle='#eff6eb';c.fillText(text,snap(b.x+width/2),b.y+7);
      occupied.push(b);c.restore();return b;
    }
    c.restore();return null;
  }
  return {drawTerminalConsole,drawEmitterTower,drawScannerPad,drawControlStation,drawSwitchPad,drawFilterNode,drawGroundSink,
    drawVentGrate,drawPropObstacle,drawHandlerAvatar,drawSignalPulse,drawSpecimenFallback,drawWorldLabel,drawConduit};
})();
if(typeof module!=='undefined')module.exports=ProceduralSprites;
