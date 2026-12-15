'use strict';
const $ = s => document.querySelector(s);
const columns = [['attention','Cần xử lý'],['running','Đang hoạt động'],['scheduled','Chờ lịch'],['stopped','Đang tắt']];
let snapshot, busy = false, loading = false;
const labels = {start:'Chạy / bật',stop:'Dừng',restart:'Khởi động lại'};
function el(tag, text, cls) {const n=document.createElement(tag);if(text !== undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function validTime(t) {return t && !['n/a','infinity','0'].includes(t);}
function render() {
  const filter=$('#search').value.toLocaleLowerCase('vi');
  const jobs=snapshot.jobs;
  $('#summary').replaceChildren(...columns.map(([state,label])=>{const n=el('div',undefined,'metric');n.append(el('strong',String(jobs.filter(j=>j.state===state).length)),el('span',label));return n;}));
  $('#board').replaceChildren(...columns.map(([state,label])=>{
    const col=el('section',undefined,'column');col.dataset.state=state;
    const rows=jobs.filter(j=>j.state===state && `${j.Id} ${j.Description} ${j.hint}`.toLocaleLowerCase('vi').includes(filter));
    const h=el('h2',label);h.append(el('span',String(rows.length)));col.append(h);
    for(const job of rows){
      const card=el('article',undefined,'card');
      card.append(el('span',job.Id.endsWith('.timer')?'LỊCH TỰ ĐỘNG':'SERVICE','kind'),el('h3',job.Description || job.Id),el('code',job.Id,'unit'),el('p',job.hint,'hint'));
      const meta=el('div',undefined,'meta');
      const lines=[`Trạng thái: ${job.ActiveState || 'unknown'} / ${job.SubState || 'unknown'}`,`Tự khởi động: ${job.UnitFileState || 'không rõ'}`];
      if(Number(job.MainPID))lines.push(`PID: ${job.MainPID}`);
      if(job.Result)lines.push(`Kết quả systemd: ${job.Result} · exit ${job.ExecMainStatus || '—'}`);
      if(validTime(job.LastTriggerUSec))lines.push(`Kích hoạt gần nhất: ${job.LastTriggerUSec}`);
      if(validTime(job.NextRun))lines.push(`Lượt kế: ${job.NextRun}`);
      if(validTime(job.InactiveEnterTimestamp))lines.push(`Về trạng thái nghỉ: ${job.InactiveEnterTimestamp}`);
      if(job.timers.length)lines.push(`Lịch điều khiển: ${job.timers.join(', ')}`);
      if(job.Triggers)lines.push(`Kích hoạt: ${job.Triggers}`);
      for(const line of lines)meta.append(el('div',line));
      card.append(meta);
      const next={attention:'Tiếp theo: kiểm tra cấu hình hoặc kết quả lỗi trước khi chạy lại.',running:'Tiếp theo: theo dõi; dừng khi cần tạm ngắt công việc.',scheduled:'Tiếp theo: chờ lịch, hoặc chạy service để thực hiện ngay.',stopped:'Tiếp theo: bật khi cần sử dụng.'};
      card.append(el('p',next[job.state],'meta'));
      const actions=el('div',undefined,'actions');
      for(const action of job.actions){const b=el('button',labels[action]);b.disabled=busy;b.addEventListener('click',()=>confirmAction(job,action));actions.append(b);}
      card.append(actions);col.append(card);
    }
    if(!rows.length)col.append(el('p','Không có tác vụ','empty'));
    return col;
  }));
  $('#updated').textContent=`Cập nhật: ${snapshot.updated_at} · tự làm mới mỗi 10 giây`;
}
function notice(text,error=false){$('#notice').textContent=text;$('#notice').classList.toggle('error',error);}
async function refresh(){
  if(loading || busy || $('#confirm').open)return;
  loading=true;
  try{const r=await fetch('/api/status');const data=await r.json();if(!r.ok)throw Error(data.error);snapshot=data;render();notice(`Đang theo dõi ${data.jobs.length} service / timer của tài khoản trên máy.`);}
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
    try{const r=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':snapshot.token},body:JSON.stringify({unit:job.Id,action})});const data=await r.json();if(!r.ok)throw Error(data.error);notice(data.message);}
    catch(e){notice(e.message,true);}
    finally{busy=false;render();setTimeout(refresh,1800);}
  };
}
$('#search').addEventListener('input',()=>snapshot&&render());
$('#refresh').addEventListener('click',refresh);
setInterval(()=>{if(!document.hidden)refresh();},10000);
refresh();
