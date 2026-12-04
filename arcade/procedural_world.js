// Work in a low-resolution pixel buffer. Only the atmosphere changes between frames.
const ProceduralWorld = (() => {
  const themes = {
    alpine_night: [/alpine|mountain|snow|summit|glacier|arctic/i, 'grate', '#101936','#68649a','#575982','#233952','#cdebf2'],
    conservatory: [/conservatory|glasshouse|fern|botanic|orchard|forest|garden/i, 'pavers', '#68a3a3','#fce3a5','#639877','#254f49','#ffe9a5'],
    noir_street: [/noir|detective|precinct|speakeasy|historical|victorian/i, 'cobble', '#201f39','#936b76','#514256','#292c40','#ffcc80'],
    abyssal_reef: [/abyss|reef|ocean|underwater|marine|aquatic|subsea/i, 'tiles', '#277281','#0a203f','#275666','#153749','#84e7d1'],
    space_observatory: [/space|orbital|airlock|reactor|observat/i, 'grate', '#111733','#40365d','#52476e','#24283e','#9be4e0'],
    industrial_lab: [/./, 'tiles', '#293540','#677e82','#465861','#293941','#b3ecd9']
  };
  function environment(config) {
    const env = config.environment || {}, t = config.theme || {}, room = t.environment || {};
    const clues = [t.title,room.setting_name,t.setting,room.layout].join(' ');
    const sceneType = Object.hasOwn(themes, env.sceneType) ? env.sceneType :
      env.sceneType ? 'industrial_lab' : Object.keys(themes).find(key => themes[key][0].test(clues)) || 'industrial_lab';
    const platform={...env.platform};
    const material=platform.material || room.floor_style;
    platform.pattern=env.surfacePattern || platform.pattern || material?.pattern || materials[material?.name || material] || themes[sceneType][1];
    const colors=palette({...env,sceneType});
    platform.deckFill ??= (env.sceneType||env.palette?null:room.primary_color||t.palette?.floor) || colors.horizonSecondary;
    platform.gridLine ??= (env.sceneType||env.palette?null:room.secondary_color||t.palette?.stripe) || colors.horizonPrimary;
    platform.borderAccent ??= (env.sceneType||env.palette?null:room.accent_color) || colors.accentGlow;
    platform.bayLeftAccent ??= t.palette?.team0 || '#77d6cc';
    platform.bayRightAccent ??= t.palette?.team1 || '#f2ab79';
    const architecture={classifier:'specimen_bay',sorter:'relay_array'}[config.archetype]||env.architecture;
    return {...env, architecture, sceneType, platform};
  }
  const round = Math.round;
  function rect(ctx, color, x, y, w, h) {
    ctx.fillStyle = color;
    ctx.fillRect(round(x), round(y), round(x+w)-round(x), round(y+h)-round(y));
  }
  // Horizontal spans keep diagonal edges and window arches on the same pixel grid.
  function polygon(ctx, color, points) {
    const vertices = points.map(([x,y]) => [round(x),round(y)]);
    const ys = vertices.map(p => p[1]);
    ctx.fillStyle = color;
    for (let y=Math.min(...ys); y<Math.max(...ys); y++) {
      const cuts = [];
      for (let i=0; i<vertices.length; i++) {
        const [x1,y1] = vertices[i], [x2,y2] = vertices[(i+1)%vertices.length];
        if (y>=Math.min(y1,y2) && y<Math.max(y1,y2)) cuts.push(round(x1+(y-y1)*(x2-x1)/(y2-y1)));
      }
      cuts.sort((a,b)=>a-b);
      for (let i=0; i+1<cuts.length; i+=2) ctx.fillRect(cuts[i],y,cuts[i+1]-cuts[i],1);
    }
  }
  function noise(i) {
    const v = Math.sin(i*127.1+311.7)*43758.5453;
    return v-Math.floor(v);
  }
  function disk(ctx,color,x,y,r) {
    r=Math.max(1,round(r));
    for(let dy=-r;dy<=r;dy++){
      const dx=round(Math.sqrt(r*r-dy*dy));
      rect(ctx,color,x-dx,y+dy,2*dx+1,1);
    }
  }
  function stars(ctx,w,h,p){
    for(let i=0;i<105;i++) rect(ctx,i%5?p.accentGlow:'#ffffff',noise(i)*w,noise(i+131)*h*.56,1+(i%9===0),1);
  }
  function alpine(ctx,w,h,p){
    stars(ctx,w,h,p);
    disk(ctx,p.accentGlow,w*.73,h*.14,h*.055);
    for(let i=0;i<6;i++){
      const r=h*.055,angle=noise(i+23)*Math.PI*2;
      disk(ctx,'#627f922b',w*.73+Math.cos(angle)*r*.65,h*.14+Math.sin(angle)*r*.65,r*(.09+noise(i)*.12));
    }
    const ridge=(base,count,color,ice)=>{
      const step=w/count;
      for(let i=-1;i<count;i++){
        const x=i*step,peak=x+step*(.32+noise(i+10)*.5),y=h*(base-.12-noise(i+count)*.19);
        polygon(ctx,color,[[x-step*.5,h*base],[peak,y],[x+step*1.7,h*base]]);
        polygon(ctx,'#00000030',[[peak,y],[peak-step*.12,y+h*.08],[peak+step*.3,h*base],[x+step*1.7,h*base]]);
        if(ice)polygon(ctx,p.accentGlow,[[peak,y],[peak+step*.18,y+h*.043],[peak+1,y+h*.026],[peak-step*.18,y+h*.047]]);
      }
      rect(ctx,color,0,h*base,w,h*(1-base));
    };
    ridge(.53,6,p.horizonPrimary,true);ridge(.68,4,p.horizonSecondary,false);
    for(let i=0;i<65;i++){
      const x=noise(i+44)*w,y=h*(.55+noise(i+81)*.26),s=3+noise(i+9)*6;
      for(let j=0;j<3;j++)polygon(ctx,'#142b35',[[x,y+j*s],[x-s*(1+j*.22),y+(j+1.7)*s],[x+s*(1+j*.22),y+(j+1.7)*s]]);
    }
  }
  function conservatory(ctx,w,h,p){
    disk(ctx,p.accentGlow,w*.63,h*.15,h*.085);
    for(let i=0;i<40;i++)disk(ctx,p.horizonPrimary,i*w/38,h*.65,h*(.08+.12*noise(i)));
    rect(ctx,p.horizonPrimary,0,h*.65,w,h*.35);
    const span=Math.max(32,round(w/5));
    for(let x=0;x<=w+span;x+=span){
      rect(ctx,p.horizonSecondary,x,h*.29,3,h*.47);
      rect(ctx,p.accentGlow,x+3,h*.29,1,h*.43);
      polygon(ctx,'#fff8bd19',[[x+span*.65,h*.14],[x+span*.77,h*.13],[x+span*.32,h*.55],[x+span*.19,h*.55]]);
      for(let dx=0;dx<span;dx++){
        const y=h*(.29-.22*Math.sqrt(Math.max(0,1-(2*dx/span-1)**2)));
        rect(ctx,p.horizonSecondary,x+dx,y,1,3);
      }
    }
    for(let i=0;i<70;i++){
      const x=w*noise(i+113),base=h*(.71+.28*noise(i+405)),lean=6+11*noise(i+77);
      for(const side of [-1,1]){
        polygon(ctx,p.horizonSecondary,[[x,base],[x+side*lean,base-lean*1.7],[x+side*(lean-1),base-lean*.4]]);
        rect(ctx,p.horizonPrimary,x,base,2,3);
      }
    }
    rect(ctx,p.horizonSecondary,0,h*.32,w,2);
    rect(ctx,p.accentGlow,0,h*.32+2,w,1);
    for(let i=0;i<72;i++){
      const x=noise(i)*w,edge=Math.abs(2*x/w-1),length=(.045+edge**3*.31)*h*(.4+noise(i+72));
      rect(ctx,p.horizonSecondary,x,0,1,length);
      for(let y=2;y<length;y+=5){
        const side=y%2?1:-1;
        polygon(ctx,y%3?p.horizonSecondary:p.horizonPrimary,[[x,y],[x+side*5,y-2],[x+side*3,y+3],[x,y+4]]);
      }
    }
  }
  function noir(ctx,w,h,p){
    for(let layer=0;layer<2;layer++){
      const step=Math.max(12,round(w/(layer?13:22)));
      for(let x=-step/2,i=0;x<w;x+=step,i++){
        const y=h*(.12+layer*.12+noise(i+layer*54)*.27),color=layer?p.horizonSecondary:p.horizonPrimary;
        rect(ctx,color,x+step*.29,y,step*.42,h-y);
        rect(ctx,color,x+2,y+5,step-3,h-y);
        for(let col=5;col<step-4;col+=5)for(let row=10;row<48;row+=6)
          if(noise(i*53+col+row)>.52)rect(ctx,p.accentGlow,x+col,y+row,2,3);
      }
    }
    for(const x of [w*.075,w*.925]){
      const y=h*.44;
      polygon(ctx,'#ffd89530',[[x-2,y],[x+2,y],[x+w*.064,h*.91],[x-w*.064,h*.91]]);
      rect(ctx,p.horizonSecondary,x-6,y,2,h*.49);rect(ctx,p.horizonSecondary,x-6,y-3,10,3);
      rect(ctx,p.accentGlow,x-2,y,6,3);
      rect(ctx,'#ffe3aa80',x-3,y+3,8,1);
      rect(ctx,p.horizonSecondary,x-8,h*.93,7,2);
    }
  }
  function reef(ctx,w,h,p){
    for(let i=0;i<6;i++){
      const x=noise(i)*w;
      polygon(ctx,'#b8fff415',[[x,0],[x+w*.025,0],[x-w*.04,h*.82],[x-w*.18,h*.82]]);
    }
    for(let layer=0;layer<2;layer++){
      const color=layer?p.horizonSecondary:p.horizonPrimary;
      for(let x=0;x<w;x+=3){
        const y=h*(.57+layer*.16+.045*Math.sin(x*.036)+.02*Math.cos(x*.09));
        rect(ctx,color,x,y,3,h-y);
      }
      for(let i=0;i<32;i++){
        const x=noise(i+layer*32)*w,y=h*(.62+layer*.16),s=2+noise(i+8)*4;
        rect(ctx,color,x,y-6*s,s,7*s);
        for(const side of [-1,1]){
          rect(ctx,color,x+Math.min(0,side*2*s),y-3*s,3*s,s);
          rect(ctx,color,x+side*2*s,y-5*s,s,3*s);
          rect(ctx,color,x+side*3*s,y-4*s,s,1);
          rect(ctx,color,x+side*3*s,y-5*s,1,s);
          if(layer)rect(ctx,'#a2e9bd55',x+side*2*s,y-5*s,s,1);
        }
      }
    }
  }
  function observatory(ctx,w,h,p){
    for(let x=0;x<w;x+=2){
      const drift=h*(.29-.21*x/w+.035*Math.sin(x*.039)+.022*Math.sin(x*.105));
      for(let band=0;band<3;band++){
        const spread=(.065-.018*band)*h*(1+.4*Math.cos(x*.06));
        rect(ctx,'#ad86c015',x,drift-spread,2,spread*2);
      }
    }
    stars(ctx,w,h,p);
    const x=w*.69,y=h*.18,r=h*.072;
    disk(ctx,p.horizonPrimary,x,y,r);
    polygon(ctx,p.accentGlow,[[x-1.7*r,y+.6*r],[x+r,y-.58*r],[x+1.6*r,y-.62*r],[x-.9*r,y+.63*r]]);
    for(let i=0;i<5;i++)rect(ctx,p.accentGlow,w*.3+i*3,h*.18+Math.floor(i/3),2,1);
    for(let x=0;x<w;x++){
      const edge=(2*x/w-1)**2,top=h*(.02+.09*edge),sill=h*(.52-.13*edge);
      rect(ctx,p.horizonSecondary,x,0,1,top);
      rect(ctx,p.horizonPrimary,x,sill,1,4);
      rect(ctx,p.horizonSecondary,x,sill+4,1,h-sill);
    }
    for(const frac of [.04,.23,.79,.96]){
      const x=w*frac;
      polygon(ctx,p.horizonSecondary,[[x-4,0],[x+2,0],[x+(frac-.5)*w*.12+4,h*.51],[x+(frac-.5)*w*.12-4,h*.51]]);
    }
  }
  function lab(ctx,w,h,p){
    const step=Math.max(25,round(w/8));
    for(let x=0;x<w;x+=step){
      const y=h*.095,base=h*.49;
      polygon(ctx,p.horizonSecondary,[[x+2,y+6],[x+8,y],[x+step-4,y],[x+step-4,base],[x+2,base]]);
      rect(ctx,p.horizonPrimary,x+6,y+10,step-14,base-y-17);
      rect(ctx,p.accentGlow,x+8,y+2,step-19,2);
      for(let j=0;j<4;j++)rect(ctx,p.horizonSecondary,x+step*.27,y+15+j*3,step*.45,1);
    }
    for(let x=0;x<w;x+=11)rect(ctx,p.horizonSecondary,x,h*.48,2,h*.13);
    rect(ctx,p.horizonSecondary,0,h*.48,w,2);
    rect(ctx,p.horizonSecondary,0,h*.58,w,h*.42);
    rect(ctx,p.horizonPrimary,0,h*.59,w,2);
    for(let x=0;x<w;x+=step){
      polygon(ctx,p.horizonPrimary,[[x,h*.62],[x+4,h*.62],[x+step,h*.89],[x+step-4,h*.89]]);
      rect(ctx,p.horizonPrimary,x,h*.65,2,h*.35);
      rect(ctx,p.accentGlow,x+6,h*.54,3,1);
    }
  }
  const scenes={alpine_night:alpine,conservatory,noir_street:noir,abyssal_reef:reef,space_observatory:observatory,industrial_lab:lab};
  function palette(env){
    const [, ,skyTop,skyBottom,horizonPrimary,horizonSecondary,accentGlow]=themes[env.sceneType]||themes.industrial_lab;
    return {skyTop,skyBottom,horizonPrimary,horizonSecondary,accentGlow,...env.palette};
  }
  function backdrop(ctx,w,h,env,p){
    const gradient=ctx.createLinearGradient(0,0,0,h*.76);
    gradient.addColorStop(0,p.skyTop);gradient.addColorStop(1,p.skyBottom);
    rect(ctx,gradient,0,0,w,h);
    const horizon=geometry(w,h,env).y;
    (scenes[env.sceneType]||lab)(ctx,w,env.layoutStyle?round(h*.72+horizon*.8):h,p);
    if(env.architecture==='relay_array'){
      // Offset silhouettes give the far antenna bank depth behind the deck.
      for(const [u,scale] of [[.09,1],[.32,.52],[.72,.65],[.91,.9]]){
        const x=w*u,base=horizon+8,size=Math.min(h*.25,w*.1)*scale;
        rect(ctx,p.horizonSecondary,x-2,base-size,4,size);
        polygon(ctx,p.horizonPrimary,[[x-size*.65,base-size*1.45],[x+size*.5,base-size],[x,base-size*.72],[x-size*.4,base-size*.93]]);
        polygon(ctx,p.accentGlow,[[x-1,base-size],[x+size*.2,base-size*1.65],[x+2,base-size]]);
        rect(ctx,p.accentGlow,x+size*.2,base-size*1.65,2,2);
      }
    }else if(env.architecture==='specimen_bay'){
      for(const u of [.16,.5,.84]){
        const x=w*u;
        rect(ctx,p.horizonSecondary,x-2,0,4,horizon);
        rect(ctx,p.horizonPrimary,x-11,2,22,5);
        rect(ctx,p.accentGlow,x-8,7,16,2);
        polygon(ctx,p.accentGlow+'20',[[x-8,9],[x+8,9],[x+22,horizon],[x-22,horizon]]);
      }
    }
  }
  function atmosphere(ctx,w,h,env,p,ms){
    const t=ms/1000;
    for(let i=0;i<28;i++){
      const x=noise(i)*w,y=noise(i+29)*h;
      switch(env.sceneType){
        case 'alpine_night':
          if(i%3===0){rect(ctx,'#e3f7ff60',(x+t*12)%w,y*.65,7,1);break;}
          // Alpine and orbital skies share the twinkling distant stars.
        case 'space_observatory':
          if(Math.sin(t*1.6+i)>.7)rect(ctx,p.accentGlow,x,y*.25,2,1);
          break;
        case 'noir_street': rect(ctx,'#e2e3ef65',(x+w-t*8%w)%w,(y+t*44)%h,1,4);break;
        case 'abyssal_reef': {
          const by=(y+h-t*(4+i%4)%h)%h;
          rect(ctx,'#abfff880',x,by,2,1);rect(ctx,'#abfff850',x-1,by+1,1,2);break;
        }
      }
    }
  }

  const materials={grate:'grate',steel_grating:'grate',metal:'grate',pavers:'pavers',stone_slate:'pavers',
    cobble:'cobble',cobblestone:'cobble',noir_concrete:'cobble',planks:'planks',wood_deck:'planks',
    tiles:'tiles',lab_tile:'tiles',circuit:'circuit',organic:'organic',bricks:'bricks'};
  function patternFor(env){
    const platform=env.platform||{},mat=platform.material;
    return env.surfacePattern || platform.pattern || mat?.pattern || materials[mat?.name||mat] || (themes[env.sceneType]||themes.industrial_lab)[1];
  }
  // A rectangular collision plane is inscribed inside the chamfered perimeter.
  function geometry(w,h,env){
    const ratios={compact:[.76,.62],balanced:[.72,.59],panoramic:[.68,.56]};
    const [baseW,baseH]=ratios[env.platform?.sceneryLayout]||ratios.balanced;
    const framing={bays:[1,.99],branches:[1.18,1.13],bench:[1.1,.92],tribunal:[1.02,1.07],
      stacks:[1.13,1.12],workbench:[1.16,.98],field:[1,1.16]};
    const [horizontal,vertical]=framing[env.layoutStyle]||[1,1];
    const rw=baseW*horizontal,rh=baseH*vertical;
    const x=round(w*(1-rw)/2),width=Math.max(1,w-2*x),height=Math.max(1,round(h*rh)),y=round(h*.93)-height;
    const bevel={bench:3,tribunal:6,stacks:2,workbench:4,field:17,branches:12,bays:9};
    const cut=Math.max(0,Math.min(bevel[env.layoutStyle]??9,Math.floor(width/12),Math.floor(height/8)));
    const inset=Math.min(Math.ceil(cut/2)+2,Math.floor((Math.min(width,height)-1)/2));
    return {x,y,width,height,cut,interior:{x:x+inset,y:y+inset,width:width-2*inset,height:height-2*inset}};
  }
  function bufferSize(w,h){
    return [Math.max(1,round(w/2)),Math.max(1,round(h/2))];
  }
  function getDeckBounds(width,height,env={}){
    const [w,h]=bufferSize(width,height),b=geometry(w,h,env).interior;
    return {x:b.x*width/w,y:b.y*height/h,width:b.width*width/w,height:b.height*height/h};
  }
  // All simulated coordinates use this inset plane, including pointer inversion.
  // Reserve space above a character's feet for artwork and below for its shadow.
  function playPlane(bounds){
    const side=Math.min(49,bounds.width*.22),top=Math.min(80,bounds.height*.65);
    const bottom=Math.min(17,bounds.height*.14);
    return {x:bounds.x+side,y:bounds.y+top,width:bounds.width-2*side,height:bounds.height-top-bottom};
  }
  function dioramaPlane(bounds){
    // Leave room for the horizon above the hardware and the deck bevel below it.
    const scale=.95,side=40,top=32,bottom=14;
    return {x:bounds.x+side,y:bounds.y+top,scale,
      width:(bounds.width-2*side)/scale,height:(bounds.height-top-bottom)/scale};
  }
  function stationPoint(style,world,count,index){
    const {leftTarget:left,rightTarget:right}=world.structures;
    const base=index%2?right:left;
    if(index<2)return base;
    const row=Math.floor(index/2),rows=Math.ceil(count/2);
    let x=base.x,y=base.y;
    if(style==='field'){
      const angle=(index-2)*Math.PI*2/Math.max(3,count-2);
      x=.5+.39*Math.cos(angle);y=.55+.4*Math.sin(angle);
    }else if(style==='workbench'){
      x=.12+.76*(index-2)/Math.max(1,count-3);y=.41;
    }else if(style==='tribunal'){
      x=.48+.4*(index-2)/Math.max(1,count-3);y=.78;
    }else{
      y=.28+row*.65/Math.max(1,rows-1);
    }
    const point={x:Math.max(.03,Math.min(.97,x)),y:Math.max(.05,Math.min(.95,y))};
    if(world.grid?.[Math.floor(point.y*12)]?.[Math.floor(point.x*20)]==='#')point.x+=point.x<.5?.06:-.06;
    return point;
  }
  function face(ctx,color,x,y,w,h,cut){
    polygon(ctx,color,[[x+cut,y],[x+w-cut,y],[x+w,y+cut],[x+w,y+h-cut],[x+w-cut,y+h],[x+cut,y+h],[x,y+h-cut],[x,y+cut]]);
  }
  function surface(ctx,b,env,fill,line){
    const kind=patternFor(env);
    const sizes={grate:[8,6],pavers:[23,13],cobble:[13,8],planks:[39,7],tiles:[21,17],circuit:[27,18],organic:[14,9],bricks:[18,8]};
    const [sw,sh]=sizes[kind]||sizes.tiles;
    for(let row=0,y=b.y;y<b.y+b.height;y+=sh,row++){
      for(let x=b.x-(row%2 && ['pavers','cobble','planks','bricks'].includes(kind)?Math.floor(sw/2):0);x<b.x+b.width;x+=sw){
        const wear=noise(x+7*y);
        if(wear>.55)rect(ctx,wear>.83?'#ffffff28':'#0b182529',x+1,y+1,sw-2,sh-2);
        switch(kind){
          case 'grate':
            rect(ctx,'#08151c88',x+1,y+1,4,2);rect(ctx,line,x+1,y+3,4,1);
            if(row%3===0)rect(ctx,line,x,y+5,sw,1);break;
          case 'pavers': {
            // Adjacent slabs share the same irregular joint at each row boundary.
            const joint=(px,py)=>round((noise(px+py*53)-.5)*6);
            const left=x+joint(x,y),right=x+sw+joint(x+sw,y);
            const lowerLeft=x+joint(x,y+sh),lowerRight=x+sw+joint(x+sw,y+sh);
            polygon(ctx,line,[[left+2,y],[right-2,y],[lowerRight-1,y+sh-2],[lowerLeft+1,y+sh-1]]);
            polygon(ctx,fill,[[left+2,y+2],[right-3,y+1],[lowerRight-3,y+sh-3],[lowerLeft+2,y+sh-2]]);
            if(noise(x+y)>.6)rect(ctx,'#ffffff25',left+4,y+3,4,1);
            break;
          }
          case 'cobble':
            face(ctx,line,x,y,sw-1,sh-1,3);
            face(ctx,fill,x+2,y+2,sw-4,sh-4,2);
            rect(ctx,'#ffffff24',x+3,y+1,3+round(noise(x+y)*3),1);break;
          case 'planks':
            rect(ctx,line,x,y,sw,1);rect(ctx,line,x,y,1,sh);
            rect(ctx,'#0e192c44',x+4,y+4,14,1);rect(ctx,line,x+2,y+2,1,1);break;
          case 'circuit':
            rect(ctx,line,x,y+5,9,1);rect(ctx,line,x+9,y+5,1,6);rect(ctx,line,x+9,y+10,10,1);
            rect(ctx,line,x+19,y+9,3,3);rect(ctx,'#ffffff26',x+20,y+10,1,1);break;
          case 'organic':
            polygon(ctx,line,[[x,y+sh],[x+sw/2,y+2],[x+sw,y],[x+sw/2,y+4]]);break;
          case 'bricks':
            rect(ctx,line,x,y,sw,1);rect(ctx,line,x,y,1,sh);break;
          default:
            rect(ctx,line,x,y,sw,1);rect(ctx,line,x,y,1,sh);
            rect(ctx,line,x+3,y+3,3,1);rect(ctx,'#00000030',x+sw-2,y+2,1,sh-3);
        }
      }
    }
  }
  function conduitPalette(env={}){
    const platform=env.platform||{},floor=platform.material?.primaryColor||platform.deckFill||palette(env).horizonSecondary;
    function channels(hex){
      const code=hex.slice(1);
      const rgb=parseInt(code.length===3?code.replace(/./g,c=>c+c):code,16);
      return [rgb>>16,(rgb>>8)&255,rgb&255];
    }
    function luminance(rgb){
      const linear=rgb.map(channel=>{
        const n=channel/255;
        return n<=.04045?n/12.92:((n+.055)/1.055)**2.4;
      });
      return linear[0]*.2126+linear[1]*.7152+linear[2]*.0722;
    }
    const rgb=channels(floor),lum=luminance(rgb);
    // Complement blue/green floors with amber and warm floors with cyan.
    const cool=Math.max(rgb[1],rgb[2])>rgb[0];
    const bright=cool?'#ffdc81':'#84fff4',deep=cool?'#3b2005':'#003142';
    const contrast=color=>{
      const other=luminance(channels(color));
      return (Math.max(lum,other)+.05)/(Math.min(lum,other)+.05);
    };
    const active=[bright,deep,'#ffffff','#000000'].find(color=>contrast(color)>=4.5);
    const darkTrack=luminance(channels(active))<.25;
    return {active,flow:darkTrack?bright:'#263443',rim:lum<.18?'#82919a':'#28343b',
      inactive:lum<.18?'#88959e':'#43515a',slot:lum<.18?'#36434c':'#aab6bb',glow:bright};
  }
  function deckLayer(ctx,w,h,env,p){
    const b=geometry(w,h,env),{x,y,width,height,cut}=b,platform=env.platform||{},mat=platform.material||{};
    const fill=mat.primaryColor||platform.deckFill||p.horizonSecondary;
    const line=platform.groutColor||mat.accentColor||platform.gridLine||p.horizonPrimary;
    const edge=platform.borderAccent||p.accentGlow,depth=Math.max(2,round(h*.018));
    // Footings extend beneath the apron into the foreground.
    const supports={bench:[.05,.95],workbench:[.14,.86],field:[.2,.8],tribunal:[.1,.42,.58,.9]};
    for(const position of supports[env.layoutStyle]||[.09,.28,.72,.91]){
      const foot=x+width*position;
      polygon(ctx,'#162831',[[foot,y+height-2],[foot+9,y+height-2],[foot+6,h],[foot+1,h]]);
      rect(ctx,line,foot+1,y+height+depth,2,h-y-height-depth);
    }
    face(ctx,'#08131d66',x+2,y+depth+2,width,height,cut);
    face(ctx,'#152530',x,y+depth,width,height,cut);
    face(ctx,line,x,y,width,height,cut);
    // Stamp to a separate clipped surface so partial boards follow the bevel.
    ctx.save();ctx.beginPath();ctx.moveTo(x+cut,y+2);
    for(const [dx,dy] of [[width-cut,2],[width-2,cut],[width-2,height-cut],[width-cut,height-2],
      [cut,height-2],[2,height-cut],[2,cut]])ctx.lineTo(x+dx,y+dy);
    ctx.clip();
    rect(ctx,fill,x,y,width,height);
    ctx.globalAlpha=.25;surface(ctx,b,env,fill,line);ctx.restore();
    const back=y-2,span=width-2*cut;
    if(env.layoutStyle==='field'){
      for(let px=x+cut;px<x+width-cut;px+=27){
        rect(ctx,line,px,back-3,2,6);rect(ctx,edge,px,back-3,2,1);
      }
    }else if(env.layoutStyle==='tribunal'){
      for(let i=0;i<3;i++){
        const inset=cut+3+i*5;
        rect(ctx,line,x+inset,back-2*i-2,width-2*inset,2);
      }
    }else if(env.layoutStyle==='stacks'){
      for(const px of [x+3,x+width-6]){
        rect(ctx,line,px,y+cut,3,height-2*cut);
        for(let py=y+cut;py<y+height-cut;py+=15)rect(ctx,edge,px,py,3,2);
      }
    }else if(env.layoutStyle==='workbench'||env.layoutStyle==='bench'){
      rect(ctx,line,x+cut,back,span,2);
      const divisions=env.layoutStyle==='workbench'?3:5;
      for(let i=0;i<divisions;i++){
        const section=span/divisions,front=y+height;
        rect(ctx,line,x+cut+i*section+2,front,section-4,depth+1);
        rect(ctx,edge,x+cut+(i+.5)*section-3,front+1,6,1);
      }
    }else{
      for(let px=x+cut+3;px<x+width-cut;px+=14){
        rect(ctx,'#0a1e28',px,y-6,3,8);rect(ctx,line,px,y-6,1,6);
      }
      rect(ctx,line,x+cut,y-6,span,2);rect(ctx,edge,x+cut,y-7,span,1);
    }
    for(let px=x+cut+4;px<x+width-cut;px+=24)rect(ctx,edge,px,y+height,4,1);
  }
  function createRenderer(width,height,env={},makeCanvas=()=>document.createElement('canvas')){
    const [w,h]=bufferSize(width,height),p=palette(env);
    function bake(draw){
      const canvas=makeCanvas();canvas.width=w;canvas.height=h;
      const ctx=canvas.getContext('2d');ctx.imageSmoothingEnabled=false;
      draw(ctx,w,h,env,p);
      return canvas;
    }
    const sky=bake(backdrop),deck=bake(deckLayer);
    return {bounds:getDeckBounds(width,height,env),draw(ctx,ms){
      ctx.save();ctx.imageSmoothingEnabled=false;ctx.scale(width/w,height/h);
      ctx.drawImage(sky,0,0);atmosphere(ctx,w,h,env,p,ms);ctx.drawImage(deck,0,0);ctx.restore();
    }};
  }
  return {environment,conduitPalette,patternFor,stationPoint,playPlane,dioramaPlane,getDeckBounds,createRenderer};
})();
if(typeof module!=='undefined')module.exports=ProceduralWorld;
