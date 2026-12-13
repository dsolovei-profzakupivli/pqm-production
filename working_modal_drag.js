/* Shared viewport dragging only; never submits, closes, reloads or mutates model data. */
window.installViewportDrag=function(dialog,target,header,{enabled=()=>true,resetOnClose=true}={}){
  if(!dialog||!target||!header||header.dataset.viewportDrag)return;
  header.dataset.viewportDrag='true';let drag=null,moved=false;
  const original={left:target.style.left,top:target.style.top,right:target.style.right,bottom:target.style.bottom,margin:target.style.margin,position:target.style.position};
  const position=(x,y)=>{const r=target.getBoundingClientRect(),bounded=target.dataset?.keepViewport==='true',scale=bounded?(Number(getComputedStyle(document.body).zoom)||1):1;target.style.left=`${Math.max(8,Math.min(x,Math.max(8,innerWidth-r.width-8)))/scale}px`;target.style.top=`${Math.max(8,Math.min(y,Math.max(8,innerHeight-(bounded?r.height:Math.min(r.height,80))-12)))/scale}px`};
  const end=e=>{if(drag&&header.hasPointerCapture(drag.id))header.releasePointerCapture(drag.id);drag=null;header.classList.remove('is-dragging')};
  header.addEventListener('pointerdown',e=>{
    if(!enabled()||e.button!==0||!e.isPrimary||e.target.closest('button,input,select,textarea,a,label,summary,[contenteditable],[role="button"]'))return;
    const r=target.getBoundingClientRect();drag={id:e.pointerId,x:e.clientX-r.left,y:e.clientY-r.top};
    if(target===dialog){target.style.position='fixed';target.style.margin='0';target.style.right='auto';target.style.bottom='auto'}position(r.left,r.top);moved=true;
    header.setPointerCapture(e.pointerId);header.classList.add('is-dragging');e.preventDefault();
  });
  header.addEventListener('pointermove',e=>{if(drag&&e.pointerId===drag.id)position(e.clientX-drag.x,e.clientY-drag.y)});
  header.addEventListener('pointerup',end);header.addEventListener('pointercancel',end);header.addEventListener('lostpointercapture',()=>{drag=null;header.classList.remove('is-dragging')});
  window.addEventListener('resize',()=>{if(dialog.open&&moved&&enabled()){const r=target.getBoundingClientRect();position(r.left,r.top)}});
  dialog.addEventListener('close',()=>{end();if(resetOnClose){Object.assign(target.style,original);moved=false}});
};
for(const id of ['columnsDialog','remarksDialog']){
  const dialog=document.getElementById(id);if(!dialog)continue;
  dialog.classList.add('working-draggable-dialog');
  installViewportDrag(dialog,dialog,dialog.querySelector('form>header'));
}

/* One layout contract for every native PQM modal, including nested/dynamic ones.
   Move existing nodes only: IDs, controls, listeners and form ownership survive. */
window.installPqmModalLayout=function(dialog){
 if(!(dialog instanceof HTMLDialogElement))return;
 const frame=dialog.querySelector(':scope>form')||dialog;
 const header=frame.querySelector(':scope>header'),footer=frame.querySelector(':scope>footer');
 if(!header||!footer)return;
 const middle=[...frame.children].filter(node=>node!==header&&node!==footer&&!(node.tagName==='INPUT'&&node.type==='hidden')&&node.tagName!=='SCRIPT'&&node.tagName!=='STYLE');
 let content;
 if(middle.length===1){content=middle[0]}
 else if(!frame.querySelector(':scope>.pqm-modal-content')){
  content=document.createElement('div');frame.insertBefore(content,footer);
  for(const node of middle)content.append(node);
 }else{content=frame.querySelector(':scope>.pqm-modal-content')}
 if(!content)return;
 dialog.classList.add('pqm-modal-shell');frame.classList.add('pqm-modal-frame');frame.dataset.keepViewport='true';
 header.classList.add('pqm-modal-header');footer.classList.add('pqm-modal-footer');content.classList.add('pqm-modal-content');
};
function installPqmModalLayouts(){document.querySelectorAll('dialog').forEach(installPqmModalLayout)}
installPqmModalLayouts();document.addEventListener('DOMContentLoaded',installPqmModalLayouts,{once:true});
document.addEventListener('beforetoggle',event=>{if(event.target instanceof HTMLDialogElement&&event.newState==='open')installPqmModalLayout(event.target)},true);
