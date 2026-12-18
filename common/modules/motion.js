// Detach inactive tabs rather than recreating their DOM, listeners or search state.
const tabs=new Map();
let active="page-home",busy=false,pending=null,homeY=0;
const panels=()=>[...document.querySelectorAll(".panel.show")];
export function rememberHomeScroll(){if(!panels().length)homeY=window.scrollY;}
export function restoreHomeScroll(){window.scrollTo({top:homeY,behavior:"instant"});}
const reduce=()=>matchMedia("(prefers-reduced-motion: reduce)").matches;
function select(target){document.querySelectorAll(".nav-link").forEach(link=>link.classList.toggle("active",link.dataset.target===target));}
function save(extra){
 const nodes=panels();
 if(!nodes.length)homeY=window.scrollY;
 const scrolls=nodes.map(panel=>[...panel.querySelectorAll(".panel-content,#screenshots,.horizontal-scroll")].map(el=>[el,el.scrollTop,el.scrollLeft]));
 const state={nodes,scrolls,url:location.href,stack:[...(window.oldTargetPage||["page-home"])],handler:window._currentClickHandler,translate:window.translateText,extra:extra?.()};
 if(state.handler)document.removeEventListener("click",state.handler);
 window._currentClickHandler=null;
 nodes.forEach(n=>n.remove());
 document.querySelectorAll(".panel:not(.show)").forEach(n=>n.remove());
 return state;
}
function restore(state,extra){
 if(state){
  extra?.(state.extra);history.replaceState({},'',state.url);window.oldTargetPage=[...state.stack];state.nodes.forEach(n=>document.body.append(n));
  state.scrolls.forEach(items=>items.forEach(([el,y,x])=>{el.scrollTop=y;el.scrollLeft=x;}));
  window.translateText=state.translate;
  if(state.handler&&state.nodes.length){window._currentClickHandler=state.handler;document.addEventListener("click",state.handler);}
 }else {window.oldTargetPage=["page-home"];const url=new URL(location.href);url.searchParams.delete('bundleID');url.searchParams.delete('note');history.replaceState({},'',url);}
 const nodes=panels();document.body.classList.toggle("no-scroll",!!nodes.length);
 window.refresher?.destroy?.();
 if(!nodes.length&&window.isPWA&&typeof PullToRefresh!=="undefined")window.refresher=PullToRefresh.init(window.refreshConfig);
 if(!nodes.length)restoreHomeScroll();
 const el=nodes.at(-1)||document.getElementById("main");
 if(el&&!reduce())el.animate?.([{opacity:.88},{opacity:1}],{duration:180,easing:"ease-out"});
}
export async function switchPersistentTab(target,build,saveExtra,restoreExtra){
 pending={target,build,saveExtra,restoreExtra};if(busy)return;busy=true;
 try{while(pending){const job=pending;pending=null;
  if(job.target===active){
   if(active==="page-home"&&panels().length){save(job.saveExtra);restore(null,job.restoreExtra);select(active);}
   else if(active!=="page-home"&&!panels().length){await job.build(active);select(active);}
   continue;
  }
  tabs.set(active,save(job.saveExtra));active=job.target;
  const state=tabs.get(active);tabs.delete(active);restore(state,job.restoreExtra);
  if(!state?.nodes.length&&active!=="page-home")await job.build(active);
  select(active);
 }}catch(error){console.error("Tab switch failed",error);}finally{busy=false;}
}
export function bindPanelGesture(panel,axis,close){
 let start=null,delta=0,frame=0,locked=false,closing=false;
 const content=panel.querySelector(".panel-content"),main=t=>axis==="Y"?t.clientY:t.clientX,cross=t=>axis==="Y"?t.clientX:t.clientY;
 const reset=()=>{if(frame)cancelAnimationFrame(frame);frame=0;start=null;locked=false;delta=0;panel.style.transition="";panel.style.transform="";};
 panel.addEventListener("touchstart",e=>{
  if(closing||e.touches.length!==1||e.target.closest("input,textarea,select,#loc,#screenshots,.horizontal-scroll,.swiper"))return;
  const t=e.touches[0];if((axis==="X"&&t.clientX>36)||(axis==="Y"&&content?.scrollTop>1))return;
  start={m:main(t),c:cross(t),time:performance.now()};delta=0;locked=false;
 },{passive:true});
 panel.addEventListener("touchmove",e=>{
  if(!start||e.touches.length!==1)return;const t=e.touches[0],d=main(t)-start.m,c=Math.abs(cross(t)-start.c);
  if(!locked){if((c>12&&c>Math.abs(d))||d< -10){reset();return;}if(d<8||d<c*1.15)return;locked=true;panel.style.transition="none";}
  if(e.cancelable)e.preventDefault();delta=Math.max(0,d);
  if(!frame)frame=requestAnimationFrame(()=>{frame=0;panel.style.transform="translate"+axis+"("+delta+"px)";});
 },{passive:false});
 panel.addEventListener("touchend",()=>{
  if(!start)return;const v=delta/Math.max(1,performance.now()-start.time),threshold=Math.min(160,(axis==="Y"?panel.clientHeight:panel.clientWidth)*.25);
  if(!locked||!(delta>threshold||(delta>38&&v>.65))){reset();return;}
  if(frame)cancelAnimationFrame(frame);frame=0;start=null;locked=false;closing=true;
  panel.style.transition="";panel.classList.remove("show");panel.style.transform="";
  let done=false;const finish=()=>{if(done)return;done=true;closing=false;panel.removeEventListener("transitionend",end);if(panel.isConnected)close();};
  const end=e=>{if(e.target===panel&&e.propertyName==="transform")finish();};
  panel.addEventListener("transitionend",end);setTimeout(finish,reduce()?0:430);
 },{passive:true});
 panel.addEventListener("touchcancel",reset,{passive:true});
}
