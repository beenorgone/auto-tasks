'use strict';
const $=s=>document.querySelector(s), token=$('meta[name=docsync-token]').content;
let data=null, profile=null, busy=false, serial=0;
const pending=new Map();
const labels={running:'Đang tải',saved:'Hoàn tất',failed:'Cần kiểm tra',interrupted:'Gián đoạn',cancelled:'Đã dừng'};
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
async function api(payload){const r=await fetch('/api/sources',payload?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':token},body:JSON.stringify(payload)}:{});const d=await r.json();if(!r.ok)throw new Error(d.message||'Không cập nhật được nguồn tải.');return d;}
function extension(method,args={}){return new Promise((resolve,reject)=>{const id=String(++serial);const timer=setTimeout(()=>{pending.delete(id);reject(new Error('Chưa kết nối extension trong Chrome Profile này. Cài extension rồi tải lại trang.'));},5000);pending.set(id,{resolve,reject,timer});window.postMessage({channel:'docsync-sources',id,method,...args},location.origin);});}
window.addEventListener('message',e=>{if(e.source!==window||e.origin!==location.origin||e.data?.channel!=='docsync-sources-reply')return;const p=pending.get(e.data.id);if(p){clearTimeout(p.timer);pending.delete(e.data.id);e.data.error?p.reject(new Error(e.data.error)):p.resolve(e.data.result);}if(e.data.refresh)refresh();});
function button(text,fn,disabled=false){const b=el('button',text,'secondary');b.disabled=disabled;b.onclick=()=>work(fn);return b;}
async function launch(source,backfill){
 if(backfill&&profile?.version!=='0.2.5')throw new Error('Kiểm tra phiên EIM cần extension 0.2.5. Bấm Reload extension DocSync Sources trong chrome://extensions rồi tải lại trang này.');
 const r=await api({action:'start',source_id:source.id,browser_id:profile.id,...(backfill?{backfill_id:backfill.id}:{})});
 try{await extension('start',{job:r.job});}catch(e){await api({action:'failed',run_id:r.job.id,browser_id:profile.id});throw e;}
}
async function work(fn){if(busy)return;busy=true;try{await fn();await refresh();}catch(e){$('#notice').textContent=e.message;}finally{busy=false;}}
function render(){
 const board=$('#board');board.replaceChildren();
 for(const [title,group] of [['Sẵn sàng','ready'],['Đang tải','running'],['Cần xử lý','attention'],['Đã lưu trữ','archived']]){
  const column=el('section',undefined,'column');column.append(el('h2',title));let count=0;
  for(const s of data.sources){const latest=data.runs.find(r=>r.source_id===s.id);const state=s.archived?'archived':latest?.state==='running'?'running':['failed','interrupted','cancelled'].includes(latest?.state)||s.browser_id!==profile?.id?'attention':'ready';if(state!==group)continue;count++;
   const card=el('article',undefined,'card');card.append(el('h3',s.account+' · '+s.shop),el('p',data.kinds[s.kind]),el('p','Profile: '+(data.profiles.find(p=>p.id===s.browser_id)?.label||s.browser_id)),el('p','Ngày file mới nhất đã nhận: '+(s.cursor||'Chưa có')));
   card.append(el('p',s.handoff==='current'?'Đích: workflow DocSync hiện tại':'Đích: giữ riêng theo nguồn · chưa gửi workflow'));
   const a=el('a','Mở trang nguồn');a.href=s.url;a.target='_blank';a.rel='noopener';card.append(a);
   if(s.notes)card.append(el('p',s.notes));
   card.append(el('p',state==='running'?'Giữ cửa sổ chạy mở. Có thể dừng sau file hiện tại.':s.browser_id!==profile?.id?'Mở DocSync trong profile đã gắn để tải.':latest?.message||'Bước tiếp theo: bấm Quét & tải.'));
   const actions=el('div',undefined,'actions');
   if(!s.archived&&latest?.state!=='running')actions.append(button('Quét & tải',()=>launch(s),!profile||s.browser_id!==profile.id));
   if(!s.archived&&s.kind==='ghtk_carrier'&&!data.backfills?.some(t=>t.source_id===s.id&&t.last_day===data.today.slice(0,4)+'-12-31'))actions.append(button('Thêm lượt bổ sung năm nay + 12 năm trước',()=>api({action:'backfill_create',source_id:s.id})));
   if(latest?.state==='running')actions.append(button('Dừng lượt tải',async()=>{await extension('stop',{run_id:latest.id});await api({action:'cancel',run_id:latest.id,browser_id:profile.id,reason:'cancel'});},s.browser_id!==profile?.id));
   actions.append(button('Ghi chú',()=>edit(s)),button(s.archived?'Khôi phục':'Lưu trữ',()=>api({action:'archive',source_id:s.id,archived:!s.archived}),latest?.state==='running'));card.append(actions);column.append(card);
  }if(!count)column.append(el('p','Chưa có nguồn.','empty'));board.append(column);
 }
 const backfills=$('#backfill-board');backfills.replaceChildren();
 for(const task of data.backfills||[]){
  const s=data.sources.find(s=>s.id===task.source_id);if(!s)continue;
  const run=data.runs.find(r=>r.id===task.run_id),running=run?.state==='running';
  const card=el('article',undefined,'card');card.append(el('h3','GHTK · '+s.account+' · '+s.shop),el('p',task.first_day+' → '+task.last_day),el('p',task.completed?'Hoàn tất':running?'Đang tải · '+(run.message||'Chuẩn bị Chrome'):run?'Cần kiểm tra · '+run.message:'Chờ bắt đầu · dùng Chrome đã đăng nhập GHTK và EIM'));
  if(task.months?.length)card.append(el('p','Tháng tiếp theo: '+task.months[0]+' · còn '+task.months.length+' tháng.'));
  if(!task.completed&&!running)card.append(button(run?'Tiếp tục phần còn thiếu':'Bắt đầu',()=>launch(s,task),!profile||s.browser_id!==profile.id||!!s.archived||data.runs.some(r=>r.state==='running')));
  if(running)card.append(button('Dừng',async()=>{await extension('stop',{run_id:run.id});await api({action:'cancel',run_id:run.id,browser_id:profile.id,reason:'cancel'});},s.browser_id!==profile?.id));
  card.append(el('p','Giữ trang DocSync và cửa sổ tải mở. File mới dùng đích xử lý của nguồn đã chọn.'));backfills.append(card);
 }
 $('#history').replaceChildren(...data.runs.map(r=>{const s=data.sources.find(s=>s.id===r.source_id);return el('div',`${s?.account||''} · ${s?.shop||''} · ${data.kinds[s?.kind]||''} | ${new Date(r.started*1000).toLocaleString('vi-VN')} | ${labels[r.state]||r.state} · ${r.saved} file. ${r.message}`,'log');}));
 $('#files').replaceChildren(...data.files.map(f=>{const s=data.sources.find(s=>s.id===f.source_id);return el('div',`${s?.account||''} · ${s?.shop||''} | ${f.day} | ${f.name} | SHA-256 ${f.sha256.slice(0,12)}…`,'log');}));
}
async function refresh(){try{data=await api();render();}catch(e){$('#notice').textContent=e.message;}}
function edit(source){const f=$('#source-form');f.reset();$('#form-error').textContent='';for(const key of ['kind','account','shop','url','first_day','browser_id','handoff'])f.elements[key].disabled=!!source;
 f.elements.browser_id.replaceChildren(...data.profiles.map(p=>{const o=el('option',p.label);o.value=p.id;return o;}));
 if(source){for(const key of ['id','kind','account','shop','url','first_day','browser_id','notes','handoff'])f.elements[key].value=source[key];}else{f.elements.browser_id.value=profile?.id||'';f.elements.url.value=data.urls.ghtk_pickup;f.elements.first_day.value=data.today.slice(0,8)+'01';}
 $('#editor-title').textContent=source?'Ghi chú nguồn tải':'Thêm nguồn tải';$('#editor').showModal();}
$('#source-form').elements.kind.onchange=()=>{const f=$('#source-form');f.elements.url.value=data.urls[f.elements.kind.value];$('#source-help').textContent=f.elements.kind.value==='shopee_orders'?'Shopee luôn xuất lại tháng hiện tại, từ đầu tháng đến hôm nay.':'GHTK chỉ tải các báo cáo/phiên chưa có trong nhật ký của nguồn.';};
$('#source-form').onsubmit=async e=>{e.preventDefault();const f=e.target;try{const p={action:'save'};for(const key of ['id','kind','account','shop','url','first_day','browser_id','notes','handoff'])p[key]=f.elements[key].value;await api(p);$('#editor').close();await refresh();}catch(e){$('#form-error').textContent=e.message;}};
$('#add').onclick=()=>{if(!profile){$('#notice').textContent='Kết nối extension trước để gắn nguồn với đúng Chrome Profile.';return;}edit();};$('#close').onclick=()=>$('#editor').close();
$('#save-profile').onclick=()=>work(async()=>{if(!profile)throw new Error('Chưa kết nối extension.');profile=await extension('label',{label:$('#profile-label').value});await api({action:'profile',browser_id:profile.id,label:profile.label});});
(async()=>{await refresh();try{profile=await extension('ping');$('#profile-label').value=profile.label;await api({action:'profile',browser_id:profile.id,label:profile.label});$('#notice').textContent='Đã kết nối '+profile.label+'. Chọn nguồn của profile này để tải.';await refresh();}catch(e){$('#notice').textContent=e.message;}})();
setInterval(()=>{if(!document.hidden&&!busy)refresh();},10000);
