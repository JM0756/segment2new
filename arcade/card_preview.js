// A static frame at card resolution. The layer cache is reused when optional artwork arrives.
function cardPreview(canvas,data,plan,tier){
  const ctx=canvas.getContext('2d'),env=ProceduralWorld.environment(data);
  env.layoutStyle??=plan.layoutStyle;
  const roles=env.fixtures||plan;
  env.fixtures=roles;
  const config={...data,environment:env},theme=data.theme;
  const anchors={...plan.anchors,...env.anchors};
  for(const [key,p] of Object.entries(data.world_physics?.structures||{})){
    const legacy={entry:[.5,.22],checkpoint:[.5,.5],leftTarget:[.24,.48],rightTarget:[.76,.48]}[key];
    if(legacy && (p.x!==legacy[0]||p.y!==legacy[1]))anchors[key]=[p.x,p.y];
  }
  const renderer=ProceduralWorld.createRenderer(canvas.width,canvas.height,env);
  const plane=ProceduralWorld.playPlane(renderer.bounds),accent=env.platform.borderAccent;
  let board;
  if(roles.nodes)board=createConduitBoard(conduitWave,{...config,environment:{...env,fixtures:roles}},tier);
  return function paint(images=[]){
    renderer.draw(ctx,800);
    ctx.save();ctx.translate(plane.x,plane.y);ctx.imageSmoothingEnabled=false;
    if(board){
      drawPipeline(ctx,board,plane.width,plane.height,{lowColor:env.platform.bayLeftAccent,highColor:env.platform.bayRightAccent,...theme},800);
    }else{
      const [cx,cy]=anchors.checkpoint;
      const options={kind:roles.checkpoint,accent,now:800};
      if(roles.checkpoint==='scanner')ProceduralSprites.drawScannerPad(ctx,cx*plane.width,cy*plane.height,options);
      else if(roles.checkpoint)ProceduralSprites.drawControlStation(ctx,cx*plane.width,cy*plane.height,options);
      for(const [i,site] of ['leftTarget','rightTarget'].entries()){
        const [u,v]=anchors[site],x=u*plane.width,y=v*plane.height;
        const entity=ProceduralSprites.visualFor(config,i);
        if(roles.choice)ProceduralSprites.drawChoice(ctx,x,y,{role:roles.choice,entity,icon:images[i],side:i,accent:entity.accentColor,now:800});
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
