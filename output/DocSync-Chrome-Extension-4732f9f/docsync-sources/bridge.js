'use strict';
if(['127.0.0.1','localhost'].includes(location.hostname)&&location.port==='8787'&&location.pathname==='/sources'){
 let active=null;
 window.addEventListener('message',e=>{
  if(e.source!==window||e.origin!==location.origin||e.data?.channel!=='docsync-sources'||!['ping','start','label','stop'].includes(e.data.method))return;
  const {id,method,job,label,run_id}=e.data;
  const previous=active;
  if(method==='start')active=job?.id;
  // Reload invalidates old content scripts: sendMessage can throw before returning a Promise.
  Promise.resolve().then(()=>chrome.runtime.sendMessage({method,job,label,run_id})).then(r=>{
   if(!r)throw new Error('no-response');
   if(r.error&&method==='start'&&active===job?.id)active=previous;
   window.postMessage({channel:'docsync-sources-reply',id,...r},location.origin);
  }).catch(()=>{
   if(method==='start'&&active===job?.id)active=previous;
   window.postMessage({channel:'docsync-sources-reply',id,error:'Cầu nối extension đã mất kết nối. Tải lại trang DocSync trong Chrome Profile này sau khi Reload extension.'},location.origin);
  });
 });
 chrome.runtime.onMessage.addListener((m,sender,reply)=>{
  if(sender.id!==chrome.runtime.id||m.channel!=='docsync-source-api'||m.run_id!==active)return;
  if(!['heartbeat','plan','receipt','done','failed','cancel','eim_inventory','eim_skip','month_done'].includes(m.payload?.action))return;
  const token=document.querySelector('meta[name=docsync-token]')?.content;
  fetch('/api/sources',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':token},body:JSON.stringify({...m.payload,run_id:active})}).then(async r=>{const d=await r.json();if(!r.ok)throw new Error(d.message);return d;}).then(result=>{reply({result});window.postMessage({channel:'docsync-sources-reply',refresh:true},location.origin);},e=>reply({error:e.message}));return true;
 });
}
