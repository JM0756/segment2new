// Cards and activity headers frame the same diorama in their own canvas viewport.
function cardPreview(canvas,data,plan,tier){
  const ctx=canvas.getContext('2d'),env=ProceduralWorld.environment(data);
  env.layoutStyle??=plan.layoutStyle;
  const roles=env.fixtures||plan;
  env.fixtures=roles;
  const config={...data,environment:env},theme=data.theme;
  const anchors={...plan.anchors,...env.anchors};
  const structures=data.world_physics?.structures||{};
  for(const [key,p] of Object.entries(structures)){
    const legacy={entry:[.5,.22],checkpoint:[.5,.5],leftTarget:[.24,.48],rightTarget:[.76,.48]}[key];
    if(legacy && (p.x!==legacy[0]||p.y!==legacy[1]))anchors[key]=[p.x,p.y];
  }
  if(roles.choice==='class-bay')for(const key of ['leftTarget','checkpoint','rightTarget'])anchors[key]=plan.anchors[key];
  const renderer=ProceduralWorld.createRenderer(canvas.width,canvas.height,env);
  const plane=ProceduralWorld.dioramaPlane(renderer.bounds),accent=env.platform.borderAccent;
  let board;
  if(roles.nodes){
    board=createConduitBoard((stage,samples,pace)=>{
      const wave=conduitWave(stage,samples,pace),points=wave.state.points;
      points.emit=[.5,.04];points.FLT=[.34,.35];points.A=[.5,.62];
      if(points.INV)points.INV=[.5,.35];
      for(const id of ['low','high','B','C'])if(points[id])points[id][1]=points.A[1];
      return wave;
    },config,tier);
  }
  return function paint(images=[],now=800){
    renderer.draw(ctx,now);
    ctx.save();ctx.translate(plane.x,plane.y);ctx.scale(plane.scale,plane.scale);ctx.imageSmoothingEnabled=false;
    if(board){
      drawPipeline(ctx,board,plane.width,plane.height,{lowColor:env.platform.bayLeftAccent,highColor:env.platform.bayRightAccent,...theme},now);
    }else{
      const [cx,cy]=anchors.checkpoint;
      if(roles.choice==='class-bay'){
        const [x,y]=anchors.entry;
        ProceduralSprites.drawHandlerAvatar(ctx,x*plane.width,y*plane.height,{...config,accent,now});
      }
      const checkpoint=structures.checkpoint;
      const options={...(typeof checkpoint?.style==='object'?checkpoint.style:{}),...checkpoint,
        kind:roles.checkpoint,accent:checkpoint?.accentColor||accent,now,active:true};
      if(roles.checkpoint==='scanner')ProceduralSprites.drawScannerPad(ctx,cx*plane.width,cy*plane.height,options);
      else if(roles.checkpoint)ProceduralSprites.drawControlStation(ctx,cx*plane.width,cy*plane.height,options);
      for(const [i,site] of ['leftTarget','rightTarget'].entries()){
        const [u,v]=anchors[site],x=u*plane.width,y=v*plane.height;
        const entity=ProceduralSprites.visualFor(config,i);
        const station=structures[site],color=i?env.platform.bayRightAccent:env.platform.bayLeftAccent;
        if(roles.choice)ProceduralSprites.drawChoice(ctx,x,y,{...(typeof station?.style==='object'?station.style:{}),...station,role:roles.choice,
          entity,icon:images[i],side:i,accent:station?.accentColor||color,now});
      }
      if(roles.choice!=='class-bay'){
        const [u,v]=anchors.entry;
        const slots=images.some(Boolean)?[0,1]:[0];
        slots.forEach(i=>{
          const x=u*plane.width+(slots.length===2?(i?22:-22):0),y=v*plane.height;
          if(images[i]){
            ctx.save();ctx.translate(x-23,y-46);ArcadeEnvironment.drawAvatarIcon(ctx,images[i],{theme,slot:i},46);ctx.restore();
          }else ProceduralSprites.drawProceduralEntity(ctx,x,y,{...ProceduralSprites.visualFor(config,i),size:31});
        });
      }
    }
    ctx.restore();
  };
}
