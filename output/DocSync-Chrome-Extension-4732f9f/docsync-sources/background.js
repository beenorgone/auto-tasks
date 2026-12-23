'use strict';
function local(url){try{const u=new URL(url);return ['127.0.0.1','localhost'].includes(u.hostname)&&u.protocol==='http:'&&u.port==='8787'&&u.pathname==='/sources';}catch{return false;}}
async function profile(){let {profile}=await chrome.storage.local.get('profile');if(!profile){profile={id:crypto.randomUUID().replaceAll('-',''),label:'Chrome · '+crypto.randomUUID().slice(0,6)};await chrome.storage.local.set({profile});}return profile;}
function valid(job){const u=new URL(job.url);return /^[a-f0-9]{32}$/.test(job.id)&&u.protocol==='https:'&&!u.search&&!u.hash&&(job.kind==='shopee_orders'?u.hostname==='banhang.shopee.vn'&&u.pathname==='/portal/sale/order':u.hostname==='khachhang.giaohangtietkiem.vn'&&(job.kind==='ghtk_carrier'?u.pathname==='/web/dong-tien/lich-su-doi-soat':job.kind==='ghtk_pickup'&&/^\/web\/chat-order\/t\/[\d_]+$/.test(u.pathname)));}
chrome.runtime.onMessage.addListener((m,sender,reply)=>{
 if(!local(sender.url)||!sender.tab?.id)return;
 (async()=>{const p=await profile();
  if(m.method==='ping')return {...p,version:chrome.runtime.getManifest().version};
  if(m.method==='label'){if(typeof m.label!=='string'||!m.label.trim()||m.label.length>100)throw new Error('Nhập tên profile.');p.label=m.label.trim();await chrome.storage.local.set({profile:p});return p;}
  if(m.method==='stop'){await chrome.storage.session.set({['stop:'+m.run_id]:true});return {ok:true};}
  if(m.method==='start'){if(!valid(m.job)||m.job.browser_id!==p.id)throw new Error('Nguồn không thuộc profile này.');await chrome.storage.session.set({['job:'+m.job.id]:{job:m.job,owner:sender.tab.id,claimed:false}});await chrome.windows.create({url:chrome.runtime.getURL('runner.html')+'#'+m.job.id,type:'popup',width:620,height:520});return {ok:true};}
  throw new Error('Thao tác extension không hợp lệ.');
 })().then(result=>reply({result}),e=>reply({error:e.message}));return true;
});
chrome.action.onClicked.addListener(()=>chrome.tabs.create({url:'http://127.0.0.1:8787/sources'}));
