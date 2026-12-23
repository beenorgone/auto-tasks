// Explicit operations only. Phone content stays in memory, never localStorage.
let phoneContext=null,phoneContextAt=0;
function showPhoneContext(screen){
  phoneContext=screen;phoneContextAt=Date.now();
  const lines=screen.nodes.filter(n=>!n.password).slice(0,150).map(n=>`${n.id}: ${n.text||n.description||n.resource||n.class}${n.focused?' [đang chọn]':''}`);
  $('ai-screen').textContent=`${screen.package}\n${lines.join('\n')}`;
  $('ai-screen').hidden=false;
  $('ai-screen-state').textContent='Đã đọc lúc '+new Date().toLocaleTimeString('vi-VN')+'. Kiểm tra nội dung trước khi chép; AI cần đọc lại trước khi thao tác.';
}
function clearPhoneContext(){phoneContext=null;phoneContextAt=0;$('ai-screen').textContent='';$('ai-screen').hidden=true;$('ai-screen-state').textContent='Đã xóa trạng thái màn hình khỏi tab.';}
window.androidScreenContext=()=>phoneContext?`\n\nTrạng thái tham khảo lúc ${new Date(phoneContextAt).toLocaleTimeString('vi-VN')} (cần đọc lại trước khi thao tác):\n`+$('ai-screen').textContent:'';
async function readPhone(){
  const serial=$('device').value;if(!serial)throw new Error('Chọn điện thoại đã cấp quyền.');
  return api('/api/productivity/snapshot',{serial});
}
$('ai-inspect').addEventListener('click',async()=>{
  const button=$('ai-inspect');button.disabled=true;$('ai-screen-state').textContent='Đang đọc… Giữ điện thoại yên.';
  try{showPhoneContext(await readPhone());}catch(e){clearPhoneContext();$('ai-screen-state').textContent=e.message;}finally{button.disabled=false;}
});
$('ai-screen-clear').addEventListener('click',clearPhoneContext);
$('device').addEventListener('change',clearPhoneContext);
window.addEventListener('pagehide',clearPhoneContext);
$('mobile-rotate').addEventListener('click',()=>{if(streaming())send({type:'rotate'});});
$('mobile-power').addEventListener('click',()=>$('screen-power').click());

const defaultShortcuts={back:'b',home:'h',recents:'r',lark:'1',zalo:'2',telegram:'3',keyboard:'k'};
const shortcutNames={back:'Quay lại',home:'Home',recents:'App gần đây',lark:'Mở Lark',zalo:'Mở Zalo',telegram:'Mở Telegram',keyboard:'Gõ trực tiếp'};
let shortcuts={...defaultShortcuts};
try{const saved=JSON.parse(localStorage.getItem('android-control-shortcuts')||'null');if(saved&&Object.keys(defaultShortcuts).every(k=>typeof saved[k]==='string'&&/^[a-z0-9]$/.test(saved[k]))&&new Set(Object.keys(defaultShortcuts).map(k=>saved[k])).size===Object.keys(defaultShortcuts).length)shortcuts=Object.fromEntries(Object.keys(defaultShortcuts).map(k=>[k,saved[k]]));}catch{}
function renderShortcuts(){
  $('shortcut-list').replaceChildren();
  for(const key of Object.keys(defaultShortcuts)){
    const row=document.createElement('label');row.className='shortcut-row';row.textContent=shortcutNames[key];
    const input=document.createElement('input');input.maxLength=1;input.value=shortcuts[key];input.setAttribute('aria-label','Alt Shift '+shortcutNames[key]);
    input.addEventListener('change',()=>{
      const value=input.value.toLowerCase();
      if(!/^[a-z0-9]$/.test(value)||Object.entries(shortcuts).some(([k,v])=>k!==key&&v===value)){
        input.value=shortcuts[key];$('shortcut-status').textContent='Chọn một chữ hoặc số chưa được dùng.';return;
      }
      shortcuts[key]=value;try{localStorage.setItem('android-control-shortcuts',JSON.stringify(shortcuts));$('shortcut-status').textContent='Đã lưu phím tắt.';}catch{$('shortcut-status').textContent='Đã đổi cho tab này; Chrome không cho lưu.';}
      updateShortcutTitles();
    });row.append(input);$('shortcut-list').append(row);
  }
  updateShortcutTitles();
}
function updateShortcutTitles(){for(const key of ['back','home','recents'])for(const button of document.querySelectorAll(`[data-key="${key}"]`))button.title='Alt+Shift+'+shortcuts[key].toUpperCase();}
$('shortcut-reset').addEventListener('click',()=>{shortcuts={...defaultShortcuts};try{localStorage.removeItem('android-control-shortcuts');}catch{}renderShortcuts();});
document.addEventListener('keydown',e=>{
  if(!e.altKey||!e.shiftKey||e.ctrlKey||e.metaKey||e.repeat||e.isComposing||e.target.closest('input,textarea,select,[contenteditable="true"]'))return;
  const name=Object.keys(shortcuts).find(k=>shortcuts[k]===e.key.toLowerCase());if(!name)return;e.preventDefault();
  if(['back','home','recents'].includes(name)){if(streaming())send({type:'key',key:name});}
  else if(name==='keyboard'){if(streaming())$('keyboard-focus').click();}
  else if(deviceReady&&!devicePaused&&!uiBusy)action('open',{app:name});
});
renderShortcuts();

let flowSteps=[],flowIndex=0,flowBusy=false,flowRunning=false,flowExpectedPackage='',flowSerial='',flowGeneration=0;
const flowLabels={'open:lark':'Mở Lark','open:zalo':'Mở Zalo','open:telegram':'Mở Telegram','open:settings':'Mở Cài đặt','key:home':'Về Home','key:back':'Quay lại','key:recents':'App gần đây','inspect:screen':'Đọc màn hình'};
function validSteps(steps){return Array.isArray(steps)&&steps.length>0&&steps.length<=20&&steps.every(s=>s&&Object.keys(s).length===2&&Object.hasOwn(flowLabels,s.kind+':'+s.value));}
function savedFlows(){try{const data=JSON.parse(localStorage.getItem('android-control-flows')||'[]');return Array.isArray(data)?data.filter(f=>f&&typeof f.name==='string'&&f.name.length<=60&&validSteps(f.steps)).slice(0,20):[];}catch{return [];}}
function refreshSavedFlows(){const selected=$('flow-saved').value;$('flow-saved').replaceChildren();for(const f of savedFlows()){const option=document.createElement('option');option.value=f.name;option.textContent=f.name;$('flow-saved').append(option);}if(Array.from($('flow-saved').options).some(o=>o.value===selected))$('flow-saved').value=selected;}
function renderFlow(){
  $('flow-steps').replaceChildren();flowSteps.forEach((s,i)=>{const li=document.createElement('li');li.textContent=flowLabels[s.kind+':'+s.value];if(i<flowIndex)li.className='done';else if(flowRunning&&i===flowIndex)li.className='current';$('flow-steps').append(li);});
  for(const id of ['flow-add','flow-clear','flow-load','flow-save','flow-delete'])$(id).disabled=flowBusy||flowRunning;
  $('flow-next').disabled=flowBusy||!flowSteps.length;
  $('flow-next').textContent=flowBusy?'Đang thực hiện…':flowRunning?'Chạy bước '+(flowIndex+1):'Bắt đầu quy trình';
}
function stopFlow(message='Đã dừng. Bắt đầu lại khi sẵn sàng.'){
  flowGeneration++;flowRunning=false;flowIndex=0;flowExpectedPackage='';flowSerial='';$('flow-status').textContent=flowBusy?'Đang dừng; bước đã gửi có thể hoàn tất.':message;renderFlow();
}
$('flow-add').addEventListener('click',()=>{if(flowSteps.length>=20){$('flow-status').textContent='Tối đa 20 bước.';return;}const [kind,value]=$('flow-step').value.split(':');flowSteps.push({kind,value});renderFlow();});
$('flow-clear').addEventListener('click',()=>{flowSteps=[];stopFlow('Đã xóa các bước trong bản soạn.');});
$('flow-save').addEventListener('click',()=>{
  const name=$('flow-name').value.trim();if(!name||!validSteps(flowSteps)){$('flow-status').textContent='Nhập tên và thêm ít nhất một bước.';return;}
  const flows=savedFlows().filter(f=>f.name!==name);if(flows.length>=20){$('flow-status').textContent='Tối đa 20 quy trình. Xóa một quy trình trước.';return;}
  flows.push({name,steps:flowSteps});try{localStorage.setItem('android-control-flows',JSON.stringify(flows));refreshSavedFlows();$('flow-saved').value=name;$('flow-status').textContent='Đã lưu. Chỉ lưu tên, app và phím điều hướng; không lưu nội dung điện thoại.';}catch{$('flow-status').textContent='Chrome không cho lưu trên máy này.';}
});
$('flow-load').addEventListener('click',()=>{const flow=savedFlows().find(f=>f.name===$('flow-saved').value);if(!flow)return;flowSteps=flow.steps.map(s=>({...s}));$('flow-name').value=flow.name;stopFlow('Đã nạp. Bấm Bắt đầu quy trình.');});
$('flow-delete').addEventListener('click',()=>{try{localStorage.setItem('android-control-flows',JSON.stringify(savedFlows().filter(f=>f.name!==$('flow-saved').value)));refreshSavedFlows();$('flow-status').textContent='Đã xóa quy trình đã lưu.';}catch{$('flow-status').textContent='Không xóa được quy trình đã lưu.';}});
$('flow-stop').addEventListener('click',()=>stopFlow());
$('device').addEventListener('change',()=>stopFlow('Đã đổi điện thoại; quy trình được dừng.'));
$('flow-next').addEventListener('click',async()=>{
  if(flowBusy||!validSteps(flowSteps))return;
  if(!flowRunning){if(!window.confirm('Để điện thoại yên trong lúc chạy. Mỗi lần bấm chỉ thực hiện một bước; không tự gửi tin. Bắt đầu?'))return;flowRunning=true;flowIndex=0;flowSerial=$('device').value;flowExpectedPackage='';}
  if(!flowSerial||flowSerial!==$('device').value){stopFlow('Chọn điện thoại rồi bắt đầu lại.');return;}
  const generation=flowGeneration;flowBusy=true;renderFlow();
  try{
    $('flow-status').textContent='Đang kiểm tra màn hình trước bước '+(flowIndex+1)+'…';
    const screen=await api('/api/productivity/snapshot',{serial:flowSerial});
    if(generation!==flowGeneration)return;
    if(flowExpectedPackage&&screen.package!==flowExpectedPackage)throw new Error('App đã thay đổi bên ngoài quy trình. Đã dừng.');
    const instruction=flowSteps[flowIndex];
    if(instruction.kind==='inspect'){showPhoneContext(screen);flowExpectedPackage=screen.package;}
    else{
      const result=await api('/api/productivity/step',{serial:flowSerial,step:instruction,token:screen.token});
      if(generation!==flowGeneration)return;
      flowExpectedPackage=result.package;
    }
    flowIndex++;
    if(flowIndex>=flowSteps.length){flowRunning=false;$('flow-status').textContent='Hoàn tất '+flowSteps.length+' bước. Có thể bắt đầu lại.';}
    else $('flow-status').textContent='Đã xong bước '+flowIndex+'/'+flowSteps.length+'. Kiểm tra điện thoại rồi bấm chạy bước tiếp.';
  }catch(e){stopFlow('Đã dừng: '+e.message);}finally{flowBusy=false;renderFlow();}
});
refreshSavedFlows();renderFlow();

let selectedFile=null,fileBusy=false;
function chooseFile(file){
  if(fileBusy)return;
  selectedFile=file||null;
  if(selectedFile&&(selectedFile.size>100*1024*1024||selectedFile.size===0)){selectedFile=null;$('file-name').textContent='Chọn tệp có dung lượng từ 1 byte đến 100 MB.';}
  else $('file-name').textContent=selectedFile?`${selectedFile.name} · ${(selectedFile.size/1024/1024).toFixed(2)} MB`:'Chưa chọn tệp · tối đa 100 MB.';
  $('file-send').disabled=!selectedFile;
}
$('file-upload').addEventListener('change',e=>chooseFile(e.target.files[0]));
for(const type of ['dragenter','dragover'])$('file-drop').addEventListener(type,e=>{e.preventDefault();$('file-drop').classList.add('dragging');});
for(const type of ['dragleave','drop'])$('file-drop').addEventListener(type,e=>{e.preventDefault();$('file-drop').classList.remove('dragging');if(type==='drop'){if(e.dataTransfer.files.length!==1){$('file-status').textContent='Chọn một tệp mỗi lần.';return;}chooseFile(e.dataTransfer.files[0]);}});
$('file-send').addEventListener('click',()=>{
  const serial=$('device').value;if(fileBusy||!selectedFile)return;if(!serial){$('file-status').textContent='Chọn điện thoại đã cấp quyền.';return;}
  const xhr=new XMLHttpRequest(),body=new FormData();body.append('file',selectedFile);
  xhr.open('POST','/api/upload?serial='+encodeURIComponent(serial));xhr.timeout=240000;fileBusy=true;$('file-send').disabled=true;$('file-upload').disabled=true;
  xhr.upload.onprogress=e=>{$('file-status').textContent=e.lengthComputable?'Đang đưa tệp lên máy tính: '+Math.round(e.loaded/e.total*100)+'%…':'Đang đọc tệp…';};
  xhr.upload.onload=()=>{$('file-status').textContent='Đang chuyển qua USB vào điện thoại…';};
  xhr.onload=()=>{let value;try{value=JSON.parse(xhr.responseText);}catch{}if(xhr.status>=200&&xhr.status<300){$('file-status').textContent='Đã chuyển: '+value.path;selectedFile=null;$('file-name').textContent='Chưa chọn tệp · tối đa 100 MB.';$('file-upload').value='';}else $('file-status').textContent=value?.error||'Không chuyển được tệp. Kiểm tra kết nối USB.';};
  xhr.onerror=()=>{$('file-status').textContent='Mất kết nối máy tính. Kiểm tra tệp trên điện thoại trước khi thử lại.';};
  xhr.ontimeout=()=>{$('file-status').textContent='Hết thời gian chờ. Kiểm tra tệp trên điện thoại trước khi thử lại.';};
  xhr.onloadend=()=>{fileBusy=false;$('file-send').disabled=!selectedFile;$('file-upload').disabled=false;};xhr.send(body);
});

// Shared-storage browser: read on demand, with no persisted phone file names.
(() => {
  let path='',chosen=null,serial='',busy=false,generation=0,nextOffset=null;
  let previewURL=null,previewRequest=null,previewGeneration=0,pendingDelete=null,deleting=false;
  const status=text=>$('phone-files-status').textContent=text;
  function controls(){
    for(const id of ['phone-files-read','phone-file-root','phone-screen-save','phone-files-next'])$(id).disabled=busy;
    $('phone-files-up').disabled=busy||!path.includes('/');
    $('phone-file-save').disabled=busy||!chosen||chosen.size>100*1024*1024;
    $('phone-file-preview').disabled=busy||!chosen;
    $('phone-files-list').querySelectorAll('button').forEach(button=>button.disabled=busy);
  }
  function clear(){closePreview();if(!deleting){pendingDelete=null;$('phone-delete-dialog').close();}generation++;nextOffset=null;$('phone-files-next').hidden=true;path='';chosen=null;serial='';$('phone-files-list').replaceChildren();$('phone-files-path').textContent='Chưa đọc thư mục.';controls();}
  async function read(nextPath,offset=0){
    if(busy||fileBusy)return;
    const device=$('device').value;if(!device){status('Chọn điện thoại đã cấp quyền trước.');return;}
    closePreview();busy=true;chosen=null;controls();const current=++generation;status('Đang đọc thư mục qua USB…');
    try{
      const result=await api('/api/files/list',{serial:device,path:nextPath,offset});
      if(current!==generation||$('device').value!==device)return;
      path=result.path;serial=device;nextOffset=result.next_offset;$('phone-files-next').hidden=nextOffset==null;$('phone-files-path').textContent=path;$('phone-files-list').replaceChildren();
      for(const entry of result.entries){
        const button=document.createElement('button');button.type='button';button.className='phone-file-entry';
        button.textContent=(entry.directory?'📁 ':'📄 ')+entry.name+(entry.directory?'':` · ${(entry.size/1024/1024).toFixed(2)} MB`);
        button.title=entry.name;
        const row=document.createElement('div');row.className='phone-file-row';
        if(!entry.directory)button.setAttribute('aria-pressed','false');
        button.addEventListener('click',()=>{
          if(entry.directory){read(entry.path);return;}
          chosen=entry;for(const node of $('phone-files-list').querySelectorAll('[aria-pressed]'))node.setAttribute('aria-pressed',String(node===button));
          status('Đã chọn '+entry.name+'. Chọn Xem trước hoặc Lưu.');controls();
        });row.append(button);
        if(!entry.directory){const view=document.createElement('button');view.textContent='Xem';view.title='Xem trước '+entry.name;view.setAttribute('aria-label','Xem trước '+entry.name);view.addEventListener('click',()=>preview(entry));row.append(view);}
        const remove=document.createElement('button');remove.textContent='Xóa';remove.className='file-delete';remove.setAttribute('aria-label','Xóa '+entry.name);remove.addEventListener('click',()=>prepareDelete(entry));row.append(remove);$('phone-files-list').append(row);
      }
      status(result.truncated?'Đang hiển thị 200 mục. Bấm Trang tệp tiếp để xem thêm.':result.entries.length?'Chọn thư mục con hoặc tệp cần lưu.':'Thư mục trống.');
    }catch(error){if(current===generation)status(error.message);}finally{busy=false;controls();}
  }
  async function save(screenshot=false){
    if(busy||fileBusy)return;
    const device=$('device').value;
    if(!device){status('Chọn điện thoại đã cấp quyền trước.');return;}
    if(!screenshot&&(!chosen||serial!==device)){clear();status('Thiết bị đã đổi. Đọc lại thư mục rồi chọn tệp.');return;}
    busy=true;fileBusy=true;controls();status(screenshot?'Đang chụp màn hình qua USB…':'Đang lấy tệp từ điện thoại qua USB…');
    const xhr=new XMLHttpRequest();xhr.open('POST','/api/files/'+(screenshot?'screenshot':'download'));xhr.setRequestHeader('Content-Type','application/json');xhr.responseType='blob';xhr.timeout=240000;
    const fallback=screenshot?'Android-Control-screenshot.png':chosen.name;
    xhr.onprogress=event=>status(event.lengthComputable?'Đang nhận tệp: '+Math.round(event.loaded/event.total*100)+'%…':'Đang nhận tệp…');
    xhr.onload=async()=>{
      if(xhr.status<200||xhr.status>=300){let message='Không tải được tệp.';try{const text=await xhr.response.text();try{message=JSON.parse(text).error||text;}catch{message=text;}}catch{}status(message);return;}
      const blobURL=URL.createObjectURL(xhr.response),link=document.createElement('a');link.href=blobURL;link.download=fallback;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(blobURL),60000);
      status('Đã gửi '+fallback+' tới trình tải xuống của Chrome. Xem tiến trình/vị trí lưu bằng Ctrl+J.');
    };
    xhr.onerror=()=>status('Mất kết nối. Kiểm tra USB rồi thử lại.');xhr.ontimeout=()=>status('Hết thời gian chờ. Kiểm tra USB rồi thử lại.');
    xhr.onloadend=()=>{busy=false;fileBusy=false;controls();};xhr.send(JSON.stringify({serial:device,path:screenshot?undefined:chosen.path}));
  }
  function closePreview(){
    previewGeneration++;previewRequest?.abort();previewRequest=null;
    $('phone-preview-content').replaceChildren();
    if(previewURL){URL.revokeObjectURL(previewURL);previewURL=null;}
    if($('phone-preview-dialog').open)$('phone-preview-dialog').close();
  }
  async function preview(entry){
    if(busy||fileBusy)return;
    const device=$('device').value;
    if(!device||serial!==device){clear();status('Đọc lại thư mục trên thiết bị hiện tại.');return;}
    closePreview();const ticket=++previewGeneration;
    busy=true;fileBusy=true;controls();
    $('phone-preview-title').textContent=entry.name;$('phone-preview-path').textContent=entry.path;
    $('phone-preview-state').textContent='Đang lấy nội dung qua USB…';$('phone-preview-dialog').showModal();
    const controller=new AbortController();previewRequest=controller;const timeout=setTimeout(()=>controller.abort(),180000);
    try{
      const response=await fetch('/api/files/preview',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({serial:device,path:entry.path}),signal:controller.signal});
      if(!response.ok){const text=await response.text();let message=text;try{message=JSON.parse(text).error||text;}catch{}throw new Error(message);}
      const mime=response.headers.get('Content-Type')||'',blob=await response.blob();
      if(ticket!==previewGeneration||device!==$('device').value)return;
      const content=$('phone-preview-content');
      if(mime.startsWith('text/plain')){const text=document.createElement('pre');text.textContent=await blob.text();if(ticket!==previewGeneration)return;content.append(text);}
      else{
        const tag=mime.startsWith('image/')?'img':mime==='application/pdf'?'iframe':mime.startsWith('video/')?'video':mime.startsWith('audio/')?'audio':null;
        if(!tag)throw new Error('Định dạng này chưa hỗ trợ xem trước.');
        previewURL=URL.createObjectURL(blob);const media=document.createElement(tag);media.src=previewURL;
        if(tag==='img'){media.alt=entry.name;media.addEventListener('error',()=>{$('phone-preview-state').textContent='Chrome không đọc được ảnh này. Lưu về máy tính để mở.';});}
        if(tag==='iframe')media.title='PDF: '+entry.name;
        if(tag==='video'||tag==='audio'){media.controls=true;media.preload='metadata';media.addEventListener('error',()=>{$('phone-preview-state').textContent='Chrome không hỗ trợ codec này. Lưu về máy tính để mở.';});}
        content.append(media);
      }
      $('phone-preview-state').textContent='Xem trước · '+(blob.size/1024/1024).toFixed(2)+' MB';
    }catch(error){if(ticket===previewGeneration)$('phone-preview-state').textContent=error.name==='AbortError'?'Đã dừng xem trước hoặc hết thời gian chờ.':error.message;}
    finally{clearTimeout(timeout);if(previewRequest===controller)previewRequest=null;busy=false;fileBusy=false;controls();}
  }
  async function prepareDelete(entry){
    if(busy||fileBusy)return;
    const device=$('device').value;
    if(!device||serial!==device){clear();status('Đọc lại thư mục trước khi xóa.');return;}
    busy=true;controls();status('Đang kiểm tra mục cần xóa…');
    try{
      const result=await api('/api/files/delete-prepare',{serial:device,path:entry.path});
      if(device!==$('device').value)return;
      pendingDelete={...result,serial:device};$('phone-delete-confirm').disabled=false;$('phone-delete-path').textContent=result.path;
      $('phone-delete-warning').textContent=result.directory?'Thư mục và toàn bộ tệp/thư mục bên trong sẽ bị xóa vĩnh viễn khỏi điện thoại. Không thể hoàn tác.':'Tệp sẽ bị xóa vĩnh viễn khỏi điện thoại. Không thể hoàn tác.';
      $('phone-delete-state').textContent='Kiểm tra đúng đường dẫn rồi xác nhận trong vòng 60 giây.';$('phone-delete-dialog').showModal();$('phone-delete-cancel').focus();
    }catch(error){status(error.message);}finally{busy=false;controls();}
  }
  $('phone-delete-confirm').addEventListener('click',async()=>{
    if(deleting||!pendingDelete)return;
    const item=pendingDelete;
    if(item.serial!==$('device').value){clear();status('Thiết bị đã đổi. Xác nhận lại mục cần xóa.');return;}
    deleting=true;busy=true;fileBusy=true;controls();$('phone-delete-confirm').disabled=true;$('phone-delete-cancel').disabled=true;$('phone-delete-state').textContent='Đang xóa…';
    let removed=false;
    try{await api('/api/files/delete',{serial:item.serial,path:item.path,token:item.token,confirm:true});removed=true;pendingDelete=null;$('phone-delete-dialog').close();}
    catch(error){pendingDelete=null;$('phone-delete-state').textContent=error.message+' Đóng hộp thoại, đọc lại và chọn Xóa để thử lại.';}
    finally{deleting=false;busy=false;fileBusy=false;$('phone-delete-confirm').disabled=!pendingDelete;$('phone-delete-cancel').disabled=false;controls();}
    if(removed){await read(path);status('Đã xóa '+item.path+'. Danh sách đã được đọc lại.');}
  });
  $('phone-delete-cancel').addEventListener('click',()=>{if(!deleting){pendingDelete=null;$('phone-delete-dialog').close();}});
  $('phone-delete-dialog').addEventListener('cancel',event=>{if(deleting)event.preventDefault();else pendingDelete=null;});
  $('phone-preview-close').addEventListener('click',closePreview);
  $('phone-preview-dialog').addEventListener('cancel',()=>closePreview());
  $('phone-file-preview').addEventListener('click',()=>{if(chosen)preview(chosen);});
  window.addEventListener('pagehide',closePreview);
  $('open-phone-files').addEventListener('click',async()=>{if(document.fullscreenElement)await document.exitFullscreen();document.body.classList.remove('tools-hidden');$('toggle-tools').setAttribute('aria-expanded','true');$('toggle-tools').textContent='Ẩn công cụ →';$('phone-files-panel').open=true;$('phone-files-panel').scrollIntoView({block:'nearest'});});
  $('phone-files-next').addEventListener('click',()=>{if(nextOffset!=null)read(path,nextOffset);});
  $('phone-files-read').addEventListener('click',()=>read($('phone-file-root').value));
  $('phone-files-up').addEventListener('click',()=>read(path.split('/').slice(0,-1).join('/')));
  $('phone-file-root').addEventListener('change',clear);
  $('phone-file-save').addEventListener('click',()=>save());$('phone-screen-save').addEventListener('click',()=>save(true));
  $('device').addEventListener('change',()=>{clear();status('Thiết bị đã đổi. Bấm Đọc thư mục để tiếp tục.');});
})();
