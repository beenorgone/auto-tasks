'use strict';
const log=document.querySelector('#log'), stopButton=document.querySelector('#stop');
const rid=location.hash.slice(1);let context, job, sourceWindow, tabId, reportId, stopped=false, pendingDownload=null, heartbeat;
function say(text){log.textContent=(log.textContent+'\n'+text).split('\n').slice(-60).join('\n');}
function sleep(ms){return new Promise(r=>setTimeout(r,ms));}
async function check(){if(stopped||(await chrome.storage.session.get('stop:'+rid))['stop:'+rid])throw new Error('cancel');}
async function api(payload){await check();const r=await chrome.tabs.sendMessage(context.owner,{channel:'docsync-source-api',run_id:rid,payload:{...payload,browser_id:job.browser_id}});if(!r||r.error)throw new Error(r?.error||'Giữ trang DocSync mở trong profile này.');return r.result;}
async function page(command,extra={},target=tabId){await check();say('Trang nguồn · '+command);const info=await chrome.tabs.get(target);const host=new URL(info.url).hostname;if(!['khachhang.giaohangtietkiem.vn','banhang.shopee.vn'].includes(host))throw new Error('login');const result=await chrome.scripting.executeScript({target:{tabId:target},func:sourcePage,args:[command,{...job,...extra}]});if(result.length!==1||result[0].error)throw new Error(result[0]?.error?.message||'coverage');if(result[0].result==null)throw new Error('coverage');return result[0].result;}
async function sourceTab(url,active){
 const [existing]=await chrome.tabs.query({windowId:sourceWindow,url});
 if(existing){
  if(active)await chrome.tabs.update(existing.id,{active:true});
  await chrome.tabs.reload(existing.id);
  return existing;
 }
 return chrome.tabs.create({windowId:sourceWindow,url,active});
}
async function loaded(id){for(let n=0;n<60;n++){await check();const t=await chrome.tabs.get(id);if(t.status==='complete'){await sleep(1200);return;}await sleep(500);}throw new Error('login');}
stopButton.onclick=async()=>{stopped=true;await chrome.storage.session.set({['stop:'+rid]:true});say('Đang dừng. File đã nhận được giữ nguyên.');if(pendingDownload?.id)await chrome.downloads.cancel(pendingDownload.id).catch(()=>{});};
// Export clicks create browser downloads. Attribute only one matching download from this exact controlled page.
function determineFilename(item,suggest){
 const p=pendingDownload;if(!p||Date.parse(item.startTime)<p.started){suggest();return;}
 if(p.attachmentUrl){
  if(item.byExtensionId===chrome.runtime.id&&item.url===p.attachmentUrl){
   suggest({filename:p.filename,conflictAction:'uniquify'});
  }else suggest();
  return;
 }
 const name=item.filename.split(/[\\/]/).pop();
 const knownExport=/^(bien_ban_doi_soat_|Order\.all\.|GHTK_bao_cao_van_hanh_va_dong_tien_)/i.test(name);
 const origin=new URL(p.referrer).origin;
 const fromSource=item.referrer===p.referrer||item.referrer===origin+'/'||
  (!item.referrer&&item.url?.startsWith('blob:'+origin+'/'));
 if(!fromSource||!p.pattern.test(name)){
  // Never let a recognizable but unattributed export fall into the watcher's loose Downloads intake.
  if(knownExport||item.referrer===p.referrer){p.unexpected=true;suggest({filename:'DocSync-Staging/unmatched/'+rid+'/'+name,conflictAction:'uniquify'});}else suggest();
  return;
 }
 if(p.id!=null){p.ambiguous=true;suggest({filename:'DocSync-Staging/unmatched/'+rid+'/'+name,conflictAction:'uniquify'});return;}
 p.id=item.id;p.name=name;suggest({filename:'DocSync-Staging/'+rid+'/'+name,conflictAction:'uniquify'});
}
chrome.downloads.onDeterminingFilename.addListener(determineFilename);
async function waitDownload(p){
 for(let n=0;n<240;n++){
  await check();if(p.ambiguous||p.unexpected)throw new Error('download');
  if(p.id!=null){const [d]=await chrome.downloads.search({id:p.id});if(!d||d.state==='interrupted'||(d.fileSize>32*1024*1024))throw new Error('download');if(d.state==='complete'){if(d.danger!=='safe'&&d.danger!=='accepted')throw new Error('download');return d.filename;}}
  await sleep(500);
 }throw new Error('download');
}
async function clickDownload(command,extra,target=tabId){
 const t=await chrome.tabs.get(target);
 const pattern=job.kind==='ghtk_carrier'?new RegExp('^bien_ban_doi_soat_'+job.shop+'_[a-z0-9-]+_\\d{9,11}_\\d+\\.(xlsx|csv)$','i'):new RegExp('^'+extra.name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'$','i');
 const p={started:Date.now(),referrer:t.url,pattern,id:null};pendingDownload=p;
 try{const clicked=await page(command,extra,target);if(!clicked)return null;return await waitDownload(p);}finally{pendingDownload=null;}
}
async function receipt(record,path){const r=await api({action:'receipt',key:record.key,path});say((r.state==='duplicate'?'Trùng nội dung · đã ghi log: ':job.handoff==='current'?'Đã giao DocSync: ':'Đã giữ riêng theo nguồn: ')+r.name);}
async function pickup(){
 say('Quét báo cáo chat, lấy ngày trong nội dung tin nhắn…');
 const rows=await page('pickupScan');const byKey=new Map(rows.map(r=>[r.key,r]));
 const {items}=await api({action:'plan',items:rows.map(({key,day,name})=>({key,day,name}))});say('Cần tải '+items.length+' file (tối đa 31/đợt).');
 for(const r of items){await check();const remote=byKey.get(r.key);say('Tải báo cáo '+r.day+' · '+job.shop);
  // Download the exact attachment URL observed in the real authenticated chat, preserving the report filename.
  const filename='DocSync-Staging/'+rid+'/'+r.name;
  const pending={started:Date.now(),attachmentUrl:remote.url,filename};
  pendingDownload=pending;
  try{
   pending.id=await chrome.downloads.download({url:remote.url,filename,conflictAction:'uniquify',saveAs:false});
   await receipt(r,await waitDownload(pending));
  }finally{pendingDownload=null;}
 }
}
async function payments(){
 await page('paymentInit');const rows=[],locations=new Map(),seen=new Set();let currentPage=0,lastDay='9999-99-99',covered=false;
 for(let p=0;p<100;p++){
  await check();const result=await page('paymentPage');const signature=result.rows.map(r=>r.key).join(',');if(!signature||seen.has(signature))throw new Error('coverage');seen.add(signature);
  for(const r of result.rows){if(r.day>lastDay)throw new Error('coverage');lastDay=r.day;if(r.day>=job.first_day&&r.day<=job.today){rows.push(r);locations.set(r.key,p);}}
  currentPage=p;say('Đã đọc trang đối soát '+(p+1)+'.');
  if(lastDay<job.first_day||!result.next){covered=true;break;}await page('paymentNext');
 }if(!covered)throw new Error('coverage');
 const {items}=await api({action:'plan',items:rows});say('Cần tải '+items.length+' phiên (tối đa 31/đợt).');
 for(const r of items){const target=locations.get(r.key);while(currentPage!==target){await page('paymentMove',{direction:currentPage>target?'prev':'next'});currentPage+=currentPage>target?-1:1;}
  say('Xuất phiên '+r.key);const path=await clickDownload('paymentExport',{key:r.key});await receipt(r,path);
 }
}
async function shopee(){
 say('Kiểm tra tài khoản và danh sách báo cáo trước khi xuất…');
 const reports=await sourceTab('https://banhang.shopee.vn/portal/settings/shop/reports/order',false);reportId=reports.id;await loaded(reportId);
 const baseline=await page('shopeeBaseline',{},reportId);
 const compact=job.today.replaceAll('-','');const name='Order.all.'+compact.slice(0,6)+'01_'+compact+'.xlsx';
 const record={key:'M:'+job.today.slice(0,7),day:job.today,name};await api({action:'plan',items:[record]});
 say('Xuất Tất cả đơn từ '+job.today.slice(0,8)+'01 đến '+job.today+'…');await page('shopeeExport');
 for(let n=0;n<30;n++){
  await check();await chrome.tabs.reload(reportId);await loaded(reportId);
  const path=await clickDownload('shopeeDownload',{name,baseline},reportId);
  if(path){await receipt(record,path);return;}say('Đang chờ báo cáo mới hoàn tất…');await sleep(3000);
 }throw new Error('download');
}
(async()=>{
 try{
  if(!/^[a-f0-9]{32}$/.test(rid))throw new Error('download');
  context=(await chrome.storage.session.get('job:'+rid))['job:'+rid];
  if(!context||context.claimed)throw new Error('Phiên này đã chạy hoặc đã đóng. Chạy lại từ DocSync.');
  job=context.job;context.claimed=true;await chrome.storage.session.set({['job:'+rid]:context});
  document.querySelector('#title').textContent=job.account+' · '+job.shop;
  await api({action:'heartbeat'});heartbeat=setInterval(()=>api({action:'heartbeat'}).catch(()=>{stopped=true;}),20000);
  sourceWindow=(await chrome.tabs.get(context.owner)).windowId;
  const tab=await sourceTab(job.url,true);tabId=tab.id;await loaded(tabId);
  if(job.kind==='ghtk_pickup')await pickup();else if(job.kind==='ghtk_carrier')await payments();else await shopee();
  await api({action:'done'});say(job.handoff==='current'?'Hoàn tất. Xem File & lịch sử và Workflows trong DocSync.':'Hoàn tất. File đang giữ riêng theo nguồn; chưa gửi workflow.');
 }catch(e){
  const reason=e.message.startsWith('coverage:')?'coverage':['login','account','coverage','cancel'].includes(e.message)?e.message:'download';
  say(({login:'Cần đăng nhập/OTP/CAPTCHA trên site, rồi chạy lại từ DocSync.',account:'Sai tài khoản/shop. Mở đúng Chrome Profile.',coverage:'Chưa kiểm tra đủ lịch sử hoặc giao diện đã thay đổi. Không bỏ qua file chưa tải.',cancel:'Đã dừng. Các file đã nhận được giữ trong log.'})[reason]||'Lượt tải chưa hoàn tất. Kiểm tra Chrome Downloads và nhật ký DocSync.');
  if(!['login','account','coverage','cancel'].includes(e.message))say(e.message);
  if(context&&job){try{const r=await chrome.tabs.sendMessage(context.owner,{channel:'docsync-source-api',run_id:rid,payload:{action:reason==='cancel'?'cancel':'failed',reason,detail:e.message,browser_id:job.browser_id}});if(r?.error)say(r.error);}catch{say('Không kết nối được DocSync. Lượt chạy sẽ hiện Gián đoạn sau 15 phút.');}}
 }finally{clearInterval(heartbeat);chrome.downloads.onDeterminingFilename.removeListener(determineFilename);stopButton.disabled=true;if(job)await chrome.storage.session.remove('job:'+rid);}
})();
