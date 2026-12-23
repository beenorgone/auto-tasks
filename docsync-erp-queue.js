'use strict';
(() => {
  const $ = id => document.getElementById(id), selected = new Set();
  let latest = null;
  let files = [], assigning = [], uploading = [], busy = false;
  const groups = [['pending','Chờ duyệt'],['approved','Đã duyệt'],['uploaded','Đã tải'],['error','Cần kiểm tra']];
  const text = (tag, value) => {const el = document.createElement(tag); el.textContent = value; return el;};
  async function api(payload, renewed=false) {
    const response = await fetch('/api/erp-queue', payload ? {method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':window.docsyncQueueToken},body:JSON.stringify(payload)} : {cache:'no-store'});
    const data = await response.json();
    if (response.status===403 && data.code==='local_token_expired' && !renewed) {
      const session = await fetch('/api/session', {cache:'no-store',headers:{'X-DocSync-Session':'renew'}});
      if (!session.ok) throw new Error('Không khôi phục được phiên. Tải lại trang để tiếp tục.');
      const current = await session.json();
      if (typeof current.token!=='string' || !current.token) throw new Error('Phiên ứng dụng không hợp lệ.');
      window.docsyncQueueToken=current.token;
      // The server rejected the first request before performing any action.
      return api(payload, true);
    }
    if (!response.ok) throw new Error(data.message || 'Không đọc được hàng chờ.'); return data;
  }
  function feedback(message, error=false) {$('feedback').textContent=message; $('feedback').classList.toggle('error',error);}
  function count() {$('count').textContent=`${selected.size} file (tối đa 30/lượt)`;}
  function choose() {if (!selected.size || selected.size>30) throw new Error('Chọn từ 1 đến 30 file.'); return [...selected];}
  async function operation(fn) {
    if (busy) return; busy=true; document.querySelectorAll('button').forEach(b=>b.disabled=true);
    try {await fn();} catch(error) {feedback(error.message,true); $('dialog-feedback').textContent=error.message;}
    finally {busy=false; document.querySelectorAll('button').forEach(b=>b.disabled=false);}
  }
  function render(data) {
    latest=data; files=data.files; $('board').replaceChildren();
    $('scope').textContent=`IVAR · MST ${data.company_tax} · Nhận chứng từ mới từ ${new Date(data.since*1000).toLocaleString('vi-VN')}. Tối đa 300 file gần nhất.`;
    $('credentials').open=!data.configured;
    for (const [state,label] of groups) {
      const column=text('section',''); column.className='column';
      const rows=files.filter(row=>state==='error'?['error','uncertain','uploading'].includes(row.state):row.state===state);
      column.append(text('h2',`${label} (${state==='error'?rows.length:(data.counts[state]||0)})`));
      if(!rows.length) column.append(text('p','Chưa có file.'));
      for(const row of rows) {
        const card=text('article','');card.className='card'; const label=text('label','');const check=document.createElement('input');check.type='checkbox';check.checked=selected.has(row.sha256);check.disabled=['uploaded','uploading','uncertain'].includes(row.state);
        check.onchange=()=>{check.checked?selected.add(row.sha256):selected.delete(row.sha256);count();};
        label.append(check,text('span',`${row.kind==='unc'?'UNC':'Hóa đơn'} · ${row.path.split('/').pop()}`));card.append(label,text('small',row.evidence));
        card.append(text('small',row.target?`PO${row.target} · ${row.field}`:'Tiếp theo: chọn PO và trường nhận.'));
        if(row.field==='invoices') card.append(text('small','ERP bóc tách, đối chiếu và đề xuất ngày hóa đơn sau khi tải. Xác nhận cập nhật trên PO.'));
        if(row.outcome) card.append(text('p',row.outcome));
        if(row.review_url) {const review=text('a','Mở PO · xem đề xuất');review.href=row.review_url;review.target='_blank';review.rel='noopener';review.className='button secondary';card.append(review);}
        if(['uncertain','uploading'].includes(row.state)) card.append(text('p','Kiểm tra lịch sử tải trên ERP trước khi xử lý tiếp.'));
        const link=text('a','Xem file');link.className='button secondary';link.target='_blank';link.rel='noopener';link.href=`/api/erp-queue/preview?sha256=${row.sha256}&token=${encodeURIComponent(window.docsyncQueueToken)}`;card.append(link);
        if(row.state==='uploaded' && row.field==='invoices') {const compare=text('button','Đối chiếu hóa đơn');compare.onclick=()=>operation(async()=>{const data=await api({action:'invoice_check',files:[row.sha256]});feedback(data.results.map(r=>r.message).join('\n'));await refresh();});card.append(compare);}
        if(!check.disabled) {const button=text('button','Chọn PO');button.onclick=()=>openAssign([row.sha256]);card.append(button);}
        if(['uncertain','uploading'].includes(row.state)) {const verify=text('button','Kiểm tra trên ERP');verify.onclick=()=>operation(async()=>{const data=await api({action:'verify',files:[row.sha256]});feedback(data.results.map(r=>r.message).join('\n'));await refresh();});card.append(verify);}
        column.append(card);
      } $('board').append(column);
    } count();
  }
  async function refresh() {
    render(await api());
    const sha=new URLSearchParams(location.search).get('preview');
    if (sha && files.some(row=>row.sha256===sha)) {
      location.replace(`/api/erp-queue/preview?sha256=${sha}&token=${encodeURIComponent(window.docsyncQueueToken)}`);
    }
  }
  function openAssign(ids) {assigning=ids;$('assign-files').textContent=ids.map(id=>files.find(row=>row.sha256===id).path.split('/').pop()).join(', ');$('dialog-feedback').textContent='';$('assign-dialog').showModal();}
  $('refresh').onclick=()=>operation(refresh);
  $('all').onchange=()=>{selected.clear();if($('all').checked)files.filter(r=>['pending','approved','error'].includes(r.state)).slice(0,30).forEach(r=>selected.add(r.sha256));render(latest);};
  $('assign').onclick=()=>operation(async()=>openAssign(choose()));$('cancel').onclick=()=>$('assign-dialog').close();
  $('search').onclick=()=>operation(async()=>{const data=await api({action:'targets',query:$('query').value});$('targets').replaceChildren(new Option('Chọn PO',''));$('fields').replaceChildren(new Option('Chọn trường',''));for(const row of data.records)$('targets').add(new Option(row.label,String(row.id)));$('dialog-feedback').textContent=data.records.length?'Chọn PO để tải danh sách trường.':'Không tìm thấy PO được phép sửa.';});
  $('targets').onchange=()=>operation(async()=>{ $('fields').replaceChildren(new Option('Chọn trường',''));if(!$('targets').value)return;const data=await api({action:'record',id:Number($('targets').value)});for(const field of data.fields)$('fields').add(new Option(`${field.label} (${field.count}/${field.max||'∞'})`,field.key));});
  $('save-target').onclick=()=>operation(async()=>{await api({action:'assign',files:assigning,id:Number($('targets').value),field:$('fields').value});$('assign-dialog').close();feedback('Đã gắn PO và trường. Tiếp theo: duyệt file.');await refresh();});
  $('approve').onclick=()=>operation(async()=>{await api({action:'approve',files:choose()});feedback('Đã duyệt. Tiếp theo: tải file đã duyệt lên ERP.');await refresh();});
  $('upload').onclick=()=>operation(async()=>{uploading=choose();const rows=uploading.map(id=>files.find(r=>r.sha256===id));if(rows.some(r=>r.state!=='approved'))throw new Error('Chỉ chọn file trong cột Đã duyệt để tải.');$('upload-summary').textContent=rows.map(r=>`${r.path.split('/').pop()} → PO${r.target} · ${r.field}${r.field==='invoices'?' · AI đối chiếu và đề xuất ngày, chờ xác nhận trên PO':''}`).join('\n');$('upload-dialog').showModal();});
  $('cancel-upload').onclick=()=>$('upload-dialog').close();
  $('confirm-upload').onclick=()=>operation(async()=>{$('upload-dialog').close();const data=await api({action:'upload',files:uploading});selected.clear();feedback(data.results.map(r=>r.message).join('\n'));await refresh();});
  $('credential-form').onsubmit=event=>{event.preventDefault();operation(async()=>{await api({action:'credential',user:$('user').value,password:$('password').value});$('password').value='';feedback('Đã lưu tài khoản ERP.');await refresh();});};
  operation(refresh);setInterval(()=>{if(!busy&&!$('assign-dialog').open&&!$('upload-dialog').open)operation(refresh);},30000);
})();
