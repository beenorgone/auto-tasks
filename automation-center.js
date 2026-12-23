'use strict';
const $ = s => document.querySelector(s);
const columns = [['attention','Cần xử lý'],['running','Đang hoạt động'],['scheduled','Chờ lịch'],['stopped','Đang tắt']];
let snapshot, busy = false, loading = false, selectedUnit = null;
const labels = {start:'Chạy / bật',stop:'Dừng',restart:'Khởi động lại'};
function el(tag, text, cls) {const n=document.createElement(tag);if(text !== undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function validTime(t) {return t && !['n/a','infinity','0'].includes(t);}
function render() {
  const focusedUnit=document.activeElement?.classList.contains('card') ? document.activeElement.dataset.unit : null;
  const filter=$('#search').value.toLocaleLowerCase('vi');
  const jobs=snapshot.jobs;
  $('#summary').replaceChildren(...columns.map(([state,label])=>{const n=el('div',undefined,'metric');n.append(el('strong',String(jobs.filter(j=>j.state===state).length)),el('span',label));return n;}));
  $('#board').replaceChildren(...columns.map(([state,label])=>{
    const col=el('section',undefined,'column');col.dataset.state=state;
    const rows=jobs.filter(j=>j.state===state && `${j.Id} ${j.Description} ${j.hint} ${j.docsync?.length?'docsync '+j.docsync.join(' '):''}`.toLocaleLowerCase('vi').includes(filter));
    const h=el('h2',label);h.append(el('span',String(rows.length)));col.append(h);
    for(const job of rows){
      const card=el('button',undefined,'card');card.type='button';card.dataset.unit=job.Id;
      card.setAttribute('aria-haspopup','dialog');card.setAttribute('aria-label',`Xem chi tiết ${job.Description || job.Id}`);
      const kind=el('span',job.Id.endsWith('.timer')?'LỊCH TỰ ĐỘNG':'SERVICE','kind');
      if(job.docsync?.length)kind.append(el('span','DOCSYNC','tag-docsync'));
      card.append(kind,el('span',job.Description || job.Id,'card-title'),el('code',job.Id,'unit'),el('span',job.hint,'hint'));
      if(validTime(job.NextRun))card.append(el('span',`Lượt kế: ${job.NextRun}`,'card-schedule'));
      card.addEventListener('click',()=>openDetails(job.Id));col.append(card);
    }
    if(!rows.length)col.append(el('p','Không có tác vụ','empty'));
    return col;
  }));
  renderFlows(filter);
  $('#updated').textContent=`Cập nhật: ${snapshot.updated_at} · tự làm mới mỗi 10 giây`;
  if(selectedUnit)renderDetails();
  if(focusedUnit){const card=[...document.querySelectorAll('.card')].find(c=>c.dataset.unit===focusedUnit);if(card)card.focus({preventScroll:true});}
}
const flowStates={running:'ĐANG CHẠY',attention:'CẦN XỬ LÝ',stopped:'ĐANG TẮT',paused:'TẠM DỪNG',external:'NGOÀI SYSTEMD'};
function renderFlows(filter){
  const flows=(snapshot.docsync_flows||[]).filter(f=>`docsync ${f.name} ${f.roleLabel} ${f.units.join(' ')} ${f.trigger}`.toLocaleLowerCase('vi').includes(filter));
  const known=new Set(snapshot.jobs.map(j=>j.Id));
  $('#docsync-flows').replaceChildren(...flows.map(f=>{
    const n=el('article',undefined,'flow');
    n.append(el('span',`${f.roleLabel.toUpperCase()} · ${flowStates[f.state]||f.state}`,`flow-state ${f.state}`),el('strong',f.name),el('p',`Kích hoạt: ${f.trigger}`),el('p',`Kết quả: ${f.output}`));
    const units=el('div',undefined,'flow-units');
    for(const u of f.unitStates){
      if(known.has(u.unit)){const b=el('button',u.unit);b.type='button';b.addEventListener('click',()=>openDetails(u.unit));units.append(b);}
      else units.append(el('code',`${u.unit} (${u.active})`,'unit'));
    }
    if(!f.unitStates.length)units.append(el('p',f.external));
    n.append(units);return n;
  }));
  if(!flows.length)$('#docsync-flows').replaceChildren(el('p',(snapshot.docsync_flows||[]).length?'Không có luồng khớp bộ lọc':'Không đọc được danh mục DocSync','empty'));
}
function renderDetails(){
  const job=snapshot.jobs.find(j=>j.Id===selectedUnit);
  if(!job){$('#detail-content').replaceChildren(el('p','Tác vụ không còn trong danh sách.'));$('#detail-actions').replaceChildren();return;}
  $('#detail-title').textContent=job.Description || job.Id;
  $('#detail-unit').textContent=job.Id;
  const content=$('#detail-content');content.replaceChildren(el('p',job.hint,'hint'));
  const fields=[['Trạng thái',`${job.ActiveState || 'unknown'} / ${job.SubState || 'unknown'}`],['Tự khởi động',job.UnitFileState || 'không rõ']];
  if(Number(job.MainPID))fields.push(['PID',job.MainPID]);
  if(job.Result)fields.push(['Kết quả systemd',`${job.Result} · exit ${job.ExecMainStatus || '—'}`]);
  if(validTime(job.LastTriggerUSec))fields.push(['Kích hoạt gần nhất',job.LastTriggerUSec]);
  if(validTime(job.NextRun))fields.push(['Lượt kế',job.NextRun]);
  if(validTime(job.InactiveEnterTimestamp))fields.push(['Về trạng thái nghỉ',job.InactiveEnterTimestamp]);
  if(job.timers.length)fields.push(['Lịch điều khiển',job.timers.join(', ')]);
  if(job.Triggers)fields.push(['Kích hoạt',job.Triggers]);
  if(job.docsync?.length)fields.push(['Luồng DocSync',job.docsync.join(', ')]);
  const list=el('dl',undefined,'detail-fields');for(const [label,value] of fields)list.append(el('dt',label),el('dd',value));content.append(list);
  const next={attention:'Kiểm tra cấu hình hoặc kết quả lỗi trước khi chạy lại.',running:'Theo dõi; dừng khi cần tạm ngắt công việc.',scheduled:'Chờ lịch, hoặc chạy service để thực hiện ngay.',stopped:'Bật khi cần sử dụng.'};
  content.append(el('p',`Tiếp theo: ${next[job.state]}`,'detail-next'),el('p',`Cập nhật: ${snapshot.updated_at}`,'meta'));
  const actions=$('#detail-actions');
  if(!job.actions.length&&job.Id==='ivar-document-sync-app.service')content.append(el('p','Đây là service của chính Automation Center nên không điều khiển tại đây. Dùng terminal: systemctl --user restart ivar-document-sync-app.service','meta'));
  // Keep focused controls stable during automatic status refreshes.
  if(actions.dataset.unit!==job.Id || actions.dataset.actions!==job.actions.join(',')){
    actions.replaceChildren(...job.actions.map(action=>{const b=el('button',labels[action]);b.type='button';b.addEventListener('click',()=>{const current=snapshot.jobs.find(j=>j.Id===selectedUnit);if(current)confirmAction(current,action);});return b;}));
    actions.dataset.unit=job.Id;actions.dataset.actions=job.actions.join(',');
  }
  actions.querySelectorAll('button').forEach(b=>b.disabled=busy);
}
function openDetails(unit){selectedUnit=unit;renderDetails();$('#details').showModal();}
function notice(text,error=false){$('#notice').textContent=text;$('#notice').classList.toggle('error',error);}
async function refresh(){
  if(loading || busy || $('#confirm').open)return;
  loading=true;
  try{const r=await fetch('/api/automation',{cache:'no-store'});const data=await r.json();if(!r.ok)throw Error(data.error);snapshot=data;render();notice(`Đang theo dõi ${data.jobs.length} service / timer của tài khoản trên máy.`);}
  catch(e){notice(`Không cập nhật được: ${e.message}. Dữ liệu cũ có thể đã thay đổi.`,true);}
  finally{loading=false;}
}
function confirmAction(job,action){
  const impact=action==='stop' ? (job.Id.endsWith('.timer') ? 'Ngăn lượt chạy tiếp theo trong phiên này. Service đang chạy vẫn tiếp tục.' : 'Có thể ngắt công việc đang thực hiện. Timer vẫn có thể khởi chạy service lại.') : 'Tác vụ có thể xử lý dữ liệu hoặc gọi các tích hợp đã cấu hình.';
  $('#confirm-text').textContent=`${labels[action]} “${job.Description || job.Id}” (${job.Id})? ${impact}`;
  const dialog=$('#confirm');dialog.returnValue='';dialog.showModal();
  dialog.onclose=async()=>{
    if(dialog.returnValue!=='ok')return;
    busy=true;render();notice('Đang gửi lệnh…');
    try{const r=await fetch('/api/automation/action',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':window.AUTOMATION_TOKEN},body:JSON.stringify({unit:job.Id,action})});const data=await r.json();if(!r.ok)throw Error(data.error);notice(data.message);}
    catch(e){notice(e.message,true);}
    finally{busy=false;render();setTimeout(refresh,1800);}
  };
}
$('#search').addEventListener('input',()=>snapshot&&render());
$('#refresh').addEventListener('click',refresh);
$('#detail-close').addEventListener('click',()=>$('#details').close());
$('#details').addEventListener('close',()=>{const unit=selectedUnit;selectedUnit=null;const card=[...document.querySelectorAll('.card')].find(c=>c.dataset.unit===unit);if(card)card.focus({preventScroll:true});});
setInterval(()=>{if(!document.hidden)refresh();},10000);
refresh();
