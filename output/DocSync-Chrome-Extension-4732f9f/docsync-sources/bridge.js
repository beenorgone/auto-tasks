'use strict';
if(['127.0.0.1','localhost'].includes(location.hostname)&&location.port==='8787'&&location.pathname==='/sources'){
 let active=null;
 window.addEventListener('message',e=>{
  if(e.source!==window||e.origin!==location.origin||e.data?.channel!=='docsync-sources'||!['ping','start','label','stop'].includes(e.data.method))return;
  const {id,method,job,label,run_id}=e.data;
  if(method==='start')active=job?.id;
  chrome.runtime.sendMessage({method,job,label,run_id}).then(r=>window.postMessage({channel:'docsync-sources-reply',id,...r},location.origin)).catch(()=>window.postMessage({channel:'docsync-sources-reply',id,error:'Extension đã cập nhật. Tải lại trang DocSync.'},location.origin));
 });
 chrome.runtime.onMessage.addListener((m,sender,reply)=>{
  if(sender.id!==chrome.runtime.id||m.channel!=='docsync-source-api'||m.run_id!==active)return;
  if(!['heartbeat','plan','receipt','done','failed','cancel'].includes(m.payload?.action))return;
  const token=document.querySelector('meta[name=docsync-token]')?.content;
  fetch('/api/sources',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':token},body:JSON.stringify({...m.payload,run_id:active})}).then(async r=>{const d=await r.json();if(!r.ok)throw new Error(d.message);return d;}).then(result=>{reply({result});window.postMessage({channel:'docsync-sources-reply',refresh:true},location.origin);},e=>reply({error:e.message}));return true;
 });
}
