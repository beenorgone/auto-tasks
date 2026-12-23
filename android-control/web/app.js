const launchParams=new URLSearchParams(location.search);
'use strict';
const $=id=>document.getElementById(id), canvas=$('screen'), ctx=canvas.getContext('2d',{alpha:false}), keyboard=$('keyboard-input'), requestedPanel=launchParams.get('panel');
let socket=null, decoder=null, config=null, pendingConfig=null, waitKey=true, currentSerial='', refreshing=false, uiBusy=false, physicalOff=false, pointerDown=false, lastMove=0, connecting=false, hasNative=false, foreignStream=false, deviceReady=false, devicePaused=false;
function notice(text,error=false){$('notice').textContent=text;$('notice').classList.toggle('error',error);}
async function api(path,body){const res=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,credentials:'same-origin'});if(!res.ok){let message=await res.text();try{message=JSON.parse(message).error||message;}catch{}throw new Error(message||`HTTP ${res.status}`);}return res.json();}
function streaming(){return socket&&socket.readyState===WebSocket.OPEN&&decoder;}
function updateControls(ready,paused=false){
  deviceReady=ready;devicePaused=paused;
  for(const el of document.querySelectorAll('[data-app],#native,#pause'))el.disabled=!ready||paused||uiBusy||connecting;
  $('browser').disabled=!ready||paused||uiBusy||connecting||foreignStream||!!streaming();
  $('browser').textContent=connecting?'Đang kết nối…':foreignStream?'Đang mở ở tab khác':streaming()?'Đang mở màn hình':'Mở màn hình';
  for(const el of document.querySelectorAll('[data-key],#screen-power,#mobile-power,#mobile-rotate,#keyboard-focus'))el.disabled=!streaming();
  $('paste').disabled=!streaming()||!$('draft').value.trim();
  $('stop').disabled=!(hasNative||socket||foreignStream)||uiBusy;
  updateQuickControls();
  window.androidPip?.sync();
  window.androidAppGroups?.sync(ready&&!paused&&!uiBusy&&!connecting);
}
async function refresh(){if(refreshing)return;refreshing=true;try{const s=await api('/api/status'),selected=$('device').value;const ready=s.devices.filter(d=>d.state==='device');const signature=JSON.stringify(ready.map(d=>[d.serial,d.model]));if($('device').dataset.signature!==signature){$('device').replaceChildren();for(const d of ready){const o=document.createElement('option');o.value=d.serial;o.textContent=`${d.model} · ${d.serial}`;$('device').append(o);}if(!ready.length){const o=document.createElement('option');o.value='';o.textContent='Chưa có máy đã cấp quyền';$('device').append(o);}if(ready.some(d=>d.serial===selected))$('device').value=selected;$('device').dataset.signature=signature;}const serial=$('device').value;window.androidPip?.audioState((s.audio||[]).includes(serial));hasNative=s.native.includes(serial);foreignStream=s.stream===serial&&!socket;const paused=s.paused===serial||(!ready.length&&s.paused);$('status').textContent=paused?'Đang tạm ngắt USB. Kiểm tra Gỡ lỗi USB đã tắt; bật lại trực tiếp trên điện thoại khi cần.':!s.devices.length?'Cắm cáp USB dữ liệu vào máy tính.':!ready.length?'Mở khóa điện thoại và cho phép gỡ lỗi USB.':s.native.includes(serial)?'Đang điều khiển trong cửa sổ scrcpy riêng.':foreignStream?'Đang mở ở tab Chrome khác. Bấm Dừng để chuyển phiên về tab này.':s.stream===serial?'Đang điều khiển trong giao diện này.':'Đã kết nối. Chọn cách điều khiển để tiếp tục.';for(const [id,on]of[['step-usb',s.devices.length],['step-ready',ready.length],['step-control',s.native.includes(serial)||s.stream===serial]])$(id).classList.toggle('active',!!on);updateControls(!!serial,!!paused);}catch(e){notice(e.message.includes('launcher')?'Phiên chưa được cấp quyền. Mở Android Control → Mở trên Chrome.':e.message,true);updateControls(false);}finally{refreshing=false;}}
async function action(name,extra={}){if(uiBusy)return;uiBusy=true;updateControls(false);try{const serial=$('device').value;if(!serial)throw new Error('Chọn điện thoại đã cấp quyền.');const result=await api('/api/'+name,{serial,...extra});notice(result.message||'Đã thực hiện.');}catch(e){notice(e.message,true);}finally{uiBusy=false;await refresh();}}
function send(value){if(value.type==='paste'&&new TextEncoder().encode(value.text).length>16000){notice('Nội dung quá dài. Dán từng phần dưới 16000 byte.',true);return;}if(socket&&socket.readyState===WebSocket.OPEN)socket.send(JSON.stringify(value));}
function resetDecoder(){if(decoder){try{decoder.close();}catch{}}decoder=null;config=null;pendingConfig=null;waitKey=true;}
function stopView(){window.androidPip?.stop();resetKeyboard();connecting=false;if(socket){socket.close();socket=null;}resetDecoder();canvas.hidden=true;$('placeholder').hidden=false;$('video-state').textContent='Đã dừng';pointerDown=false;physicalOff=false;$('screen-power').textContent='Tắt màn hình vật lý';}
function avcCodec(bytes){for(let i=0;i<bytes.length-6;i++){let n=-1;if(bytes[i]===0&&bytes[i+1]===0&&bytes[i+2]===1)n=i+3;else if(bytes[i]===0&&bytes[i+1]===0&&bytes[i+2]===0&&bytes[i+3]===1)n=i+4;if(n>=0&&(bytes[n]&31)===7)return 'avc1.'+Array.from(bytes.slice(n+1,n+4)).map(v=>v.toString(16).padStart(2,'0')).join('');}return null;}
function framePacket(buffer){if(!decoder||buffer.byteLength<12)return;const v=new DataView(buffer),rawFlags=v.getBigUint64(0),isSession=!!(rawFlags&(1n<<63n)),isConfig=!!(rawFlags&(1n<<62n)),key=!!(rawFlags&(1n<<61n)),pts=Number(rawFlags&((1n<<61n)-1n));if(isSession){canvas.width=v.getUint32(4);canvas.height=v.getUint32(8);fitScreen();decoder.reset();config=null;waitKey=true;return;}const raw=new Uint8Array(buffer,12);if(isConfig){pendingConfig=raw.slice();const codec=avcCodec(raw);if(codec){config={codec,optimizeForLatency:true,hardwareAcceleration:'no-preference'};decoder.configure(config);waitKey=true;}return;}if(!config||waitKey&&!key)return;if(decoder.state!=='configured')return;let bytes=raw;if(key&&pendingConfig){bytes=new Uint8Array(pendingConfig.length+raw.length);bytes.set(pendingConfig);bytes.set(raw,pendingConfig.length);}waitKey=false;if(decoder.decodeQueueSize>30){decoder.reset();decoder.configure(config);waitKey=true;send({type:'reset'});return;}decoder.decode(new EncodedVideoChunk({type:key?'key':'delta',timestamp:pts,data:bytes}));}
async function startBrowser(){if(uiBusy)return;if(!('VideoDecoder'in window)){notice('Chrome này chưa hỗ trợ giải mã WebCodecs. Dùng nút Mở cửa sổ scrcpy riêng.',true);return;}const serial=$('device').value;if(!serial)return;stopView();connecting=true;updateControls(deviceReady,devicePaused);currentSerial=serial;$('video-state').textContent='Đang mở video…';const ws=new WebSocket(`ws://${location.host}/stream?serial=${encodeURIComponent(serial)}`);socket=ws;updateControls(deviceReady,devicePaused);ws.binaryType='arraybuffer';ws.onmessage=e=>{if(socket!==ws)return;try{if(typeof e.data==='string'){const value=JSON.parse(e.data);if(value.type==='error'){connecting=false;notice(value.message,true);updateControls(deviceReady,devicePaused);return;}if(value.type==='ready'){canvas.width=value.width;canvas.height=value.height;decoder=new VideoDecoder({output:frame=>{try{const resized=canvas.width!==frame.displayWidth||canvas.height!==frame.displayHeight,first=canvas.hidden;if(resized){canvas.width=frame.displayWidth;canvas.height=frame.displayHeight;}ctx.drawImage(frame,0,0);window.androidPip?.frame(frame);canvas.hidden=false;connecting=false;if(resized||first)fitScreen();$('placeholder').hidden=true;$('video-state').textContent='Trực tiếp · 30 FPS tối đa';updateControls(true);}finally{frame.close();}},error:err=>{stopView();updateControls(deviceReady,devicePaused);notice('Không giải mã được video: '+err.message+'. Thử mở lại hoặc dùng cửa sổ riêng.',true);}});notice('Đã mở màn hình. Chạm vào điện thoại trong khung để thao tác.');}}else framePacket(e.data);}catch(err){stopView();updateControls(deviceReady,devicePaused);notice('Lỗi video: '+err.message,true);}};ws.onerror=()=>notice('Không mở được phiên. Đóng cửa sổ điều khiển khác rồi thử lại.',true);ws.onclose=()=>{if(socket!==ws)return;socket=null;connecting=false;window.androidPip?.stop();resetDecoder();canvas.hidden=true;$('placeholder').hidden=false;$('video-state').textContent='Phiên đã ngắt';updateControls(!!$('device').value);refresh();};}
function point(e){const r=canvas.getBoundingClientRect();return{x:Math.max(0,Math.min(canvas.width-1,Math.floor((e.clientX-r.left)*canvas.width/r.width))),y:Math.max(0,Math.min(canvas.height-1,Math.floor((e.clientY-r.top)*canvas.height/r.height))),width:canvas.width,height:canvas.height};}
canvas.addEventListener('pointerdown',e=>{if(!streaming()||e.button!==0)return;e.preventDefault();focusKeyboard(e);canvas.setPointerCapture(e.pointerId);pointerDown=true;send({type:'touch',action:0,...point(e)});});
canvas.addEventListener('pointermove',e=>{if(!pointerDown||performance.now()-lastMove<22)return;lastMove=performance.now();send({type:'touch',action:2,...point(e)});});
function release(e){if(!pointerDown)return;pointerDown=false;send({type:'touch',action:1,...point(e)});}
canvas.addEventListener('pointerup',release);canvas.addEventListener('pointercancel',release);canvas.addEventListener('lostpointercapture',release);
canvas.addEventListener('wheel',e=>{if(!streaming())return;e.preventDefault();send({type:'scroll',...point(e),dx:Math.max(-8,Math.min(8,-e.deltaX/100)),dy:Math.max(-8,Math.min(8,-e.deltaY/100))});},{passive:false});
canvas.addEventListener('contextmenu',e=>e.preventDefault());
// Use a real edit control so the desktop input method can compose Vietnamese.
// Canvas alone cannot host IME. Text is sent only after composition commits.
let composing=false,compositionTimer=null;
function keyboardIndicator(active){
  $('keyboard-focus').setAttribute('aria-pressed',String(active));
  $('keyboard-focus').textContent=active?'Bàn phím đã nối':'Gõ trực tiếp';
  canvas.classList.toggle('keyboard-active',active);
}
function resetKeyboard(){
  clearTimeout(compositionTimer);compositionTimer=null;composing=false;
  keyboard.value='';keyboardIndicator(false);
  if(document.activeElement===keyboard)keyboard.blur();
}
function focusKeyboard(event){
  if(!streaming())return;
  if(typeof event?.clientX==='number'){
    const area=document.querySelector('.screen-area'),r=area.getBoundingClientRect();
    keyboard.style.left=Math.max(0,Math.min(r.width-3,event.clientX-r.left))+'px';
    keyboard.style.top=Math.max(0,Math.min(r.height-3,event.clientY-r.top))+'px';
  }
  keyboard.focus({preventScroll:true});
}
function flushKeyboard(){
  clearTimeout(compositionTimer);compositionTimer=null;
  if(composing)return;
  const text=keyboard.value;keyboard.value='';
  if(!streaming()||!text)return;
  send({type:/^[\x20-\x7e]{1,300}$/.test(text)?'text':'paste',text});
}
canvas.addEventListener('focus',focusKeyboard);
$('keyboard-focus').addEventListener('click',focusKeyboard);
keyboard.addEventListener('focus',()=>{keyboardIndicator(true);notice('Bàn phím đã nối. Gõ trực tiếp; Ctrl+V để dán. Tiếng Việt hiện khi bộ gõ chốt chữ.');});
keyboard.addEventListener('blur',()=>{
  // Do not commit preedit to a different field after the user changes focus.
  clearTimeout(compositionTimer);compositionTimer=null;
  composing=false;keyboard.value='';keyboardIndicator(false);
});
keyboard.addEventListener('compositionstart',()=>{composing=true;$('keyboard-focus').textContent='Đang gõ dấu…';});
keyboard.addEventListener('compositionend',()=>{
  composing=false;keyboardIndicator(document.activeElement===keyboard);
  clearTimeout(compositionTimer);
  compositionTimer=setTimeout(flushKeyboard,0);
});
keyboard.addEventListener('input',e=>{
  if(composing||e.isComposing||compositionTimer!==null)return;
  flushKeyboard();
});
keyboard.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&document.fullscreenElement){document.exitFullscreen();return;}
  if(!streaming()||composing||e.isComposing||e.keyCode===229)return;
  if(e.key==='Enter'&&compositionTimer!==null){e.preventDefault();return;}
  if(e.ctrlKey||e.metaKey){
    if(e.key.toLowerCase()==='a'){e.preventDefault();send({type:'key',key:'select_all'});}
    return;
  }
  const keys={Backspace:'backspace',Delete:'delete',Enter:'enter',Escape:'back',
    Home:'home',ArrowLeft:'left',ArrowRight:'right',ArrowUp:'up',ArrowDown:'down',Tab:'tab'};
  if(keys[e.key]){e.preventDefault();flushKeyboard();send({type:'key',key:keys[e.key]});}
  // Printable text uses input/composition events, preserving OS keyboard layout.
});
keyboard.addEventListener('paste',e=>{
  if(!streaming())return;
  e.preventDefault();clearTimeout(compositionTimer);compositionTimer=null;
  composing=false;keyboard.value='';
  const text=e.clipboardData?.getData('text/plain');
  if(text)send({type:'paste',text});
});
document.querySelectorAll('[data-app]').forEach(el=>el.addEventListener('click',()=>action('open',{app:el.dataset.app})));
document.querySelectorAll('[data-key]').forEach(el=>el.addEventListener('click',()=>send({type:'key',key:el.dataset.key})));
$('browser').addEventListener('click',startBrowser);$('native').addEventListener('click',async()=>{stopView();await action('native');$('video-state').textContent='Cửa sổ scrcpy riêng';});
$('stop').addEventListener('click',async()=>{stopView();await action('stop');});$('refresh').addEventListener('click',refresh);
$('device').addEventListener('change',()=>{if(currentSerial!==$('device').value)stopView();refresh();});
$('paste').addEventListener('click',()=>{const text=$('draft').value;if(!text)return;send({type:'paste',text});notice('Đã dán vào ô đang chọn. Kiểm tra người nhận và nội dung trước khi bấm Gửi trên điện thoại.');});
$('clear').addEventListener('click',()=>{$('draft').value='';$('draft').focus();updateControls(deviceReady,devicePaused);});
$('draft').addEventListener('input',()=>{$('paste').disabled=!streaming()||!$('draft').value.trim();});
$('screen-power').addEventListener('click',()=>{physicalOff=!physicalOff;send({type:'screen',on:!physicalOff});$('screen-power').textContent=physicalOff?'Bật màn hình vật lý':'Tắt màn hình vật lý';});
$('pause').addEventListener('click',()=>$('pause-dialog').showModal());$('pause-cancel').addEventListener('click',()=>$('pause-dialog').close());$('pause-confirm').addEventListener('click',async()=>{$('pause-dialog').close();stopView();await action('pause',{confirm:true});});
window.addEventListener('pagehide',()=>{stopView();$('draft').value='';});
async function authenticate(){try{const token=location.hash.slice(1);history.replaceState(null,'',location.pathname+'?mode='+(launchParams.get('mode')==='app'?'app':'chrome'));if(token){const r=await fetch('/auth',{method:'POST',headers:{'X-Launch-Token':token},credentials:'same-origin'});if(!r.ok)throw new Error('Phiên không hợp lệ. Mở lại từ Android Control.');notice('Chọn đúng ô nhập trước khi dán. Tránh thao tác đồng thời trên điện thoại.');}await refresh();if(requestedPanel==='settings')$('quick-settings').open=true;
    const requested=launchParams,serial=requested.get('serial');
    if(serial&&Array.from($('device').options).some(o=>o.value===serial)){
      $('device').value=serial;await refresh();
      if(requested.get('resume')==='1')await startBrowser();
    }}catch(e){notice(e.message,true);}}
window.addEventListener('hashchange',authenticate);authenticate();setInterval(refresh,3000);


// Fit both axes without stretching; pointer coordinates stay relative to the
// actual canvas, including after rotation, sidebar collapse and fullscreen.
function fitScreen(){
  const area=document.querySelector('.screen-area');
  if(!canvas.width||!canvas.height)return;
  const scale=Math.min(area.clientWidth/canvas.width,area.clientHeight/canvas.height);
  if(scale<=0)return;
  const width=Math.floor(canvas.width*scale)+'px',height=Math.floor(canvas.height*scale)+'px';
  if(canvas.style.width!==width)canvas.style.width=width;
  if(canvas.style.height!==height)canvas.style.height=height;
}
new ResizeObserver(fitScreen).observe(document.querySelector('.screen-area'));
$('toggle-menus').addEventListener('click',()=>{
  const collapsed=document.body.classList.toggle('menus-collapsed');
  $('toggle-menus').setAttribute('aria-expanded',String(!collapsed));
  $('toggle-menus').textContent=collapsed?'☰ Menu':'⌃ Thu menu';
});
$('toggle-tools').addEventListener('click',()=>{
  const hidden=document.body.classList.toggle('tools-hidden');
  $('toggle-tools').setAttribute('aria-expanded',String(!hidden));
  $('toggle-tools').textContent=hidden?'← Hiện công cụ':'Ẩn công cụ →';
});
$('fullscreen').setAttribute('aria-pressed','false');
$('fullscreen').addEventListener('click',async()=>{
  try{
    if(document.fullscreenElement)await document.exitFullscreen();
    else await document.querySelector('.viewer').requestFullscreen();
  }catch{notice('Chrome chưa cho phép toàn màn hình. Bạn có thể dùng F11 hoặc Ẩn công cụ.',true);}
});
document.addEventListener('fullscreenchange',()=>{
  const active=!!document.fullscreenElement;
  $('fullscreen').textContent=active?'Thoát toàn màn hình':'Toàn màn hình';
  $('fullscreen').setAttribute('aria-pressed',String(active));
  $('toggle-tools').hidden=active;
  if(active)focusKeyboard();
  fitScreen();
});
document.querySelectorAll('.copy-command').forEach(button=>button.addEventListener('click',async()=>{
  try{
    await navigator.clipboard.writeText(button.dataset.command);
    button.textContent='Đã chép';
    setTimeout(()=>{button.textContent='Chép';},1500);
  }catch{notice('Không chép được lệnh. Hãy chọn và sao chép văn bản lệnh.',true);}
}));

// Quick settings are read on demand, never polled or written on page load.
let quickState=null,quickSerial='',quickBusy=false;
const quickFields={adaptive_brightness:'quick-auto',brightness:'quick-brightness',screen_timeout:'quick-timeout',
  media_volume:'quick-media',ring_volume:'quick-ring',vibrate_when_ringing:'quick-vibrate',
  fast_charging:'quick-fast',super_fast_charging:'quick-super',enhanced_processing:'quick-processing'};
function updateQuickControls(){
  const ready=deviceReady&&!devicePaused&&!quickBusy&&!uiBusy;
  const loaded=ready&&quickState&&quickSerial===$('device').value;
  $('quick-read').disabled=!ready;
  for(const [key,id]of Object.entries(quickFields)){
    $(id).disabled=!loaded||quickState?.[key]==null||(key==='brightness'&&$('quick-auto').checked);
  }
  document.querySelectorAll('.quick-apply').forEach(button=>{button.disabled=!loaded;});
}
function quickLabels(){
  $('brightness-value').textContent=quickState?.brightness==null?'—':Math.round(Number($('quick-brightness').value)/255*100)+'%';
  for(const name of ['media','ring']){
    const state=quickState?.[name+'_volume'];
    $(name+'-value').textContent=state?$('quick-'+name).value+'/'+state.max:'—';
  }
}
function renderQuickSettings(state){
  quickState=state;quickSerial=$('device').value;
  for(const [key,id]of Object.entries(quickFields)){
    const value=state[key];
    if($(id).type==='checkbox')$(id).checked=!!value;
    else if(value!=null){
      if(key.endsWith('_volume')){for(const field of ['min','max'])$(id)[field]=value[field];$(id).value=value.value;}
      else {if(key==='screen_timeout'&&!Array.from($(id).options).some(o=>Number(o.value)===value)){const option=document.createElement('option');option.value=value;option.textContent=Math.round(value/1000)+' giây (hiện tại)';$(id).append(option);}$(id).value=value;}
    }
  }
  quickLabels();updateQuickControls();
  $('quick-status').textContent='Đã đọc từ điện thoại. Bấm Áp dụng để đổi.';
}
async function loadQuickSettings(force=false){
  if(!deviceReady||devicePaused||quickBusy)return;
  quickBusy=true;updateQuickControls();$('quick-status').textContent='Đang đọc…';
  try{const result=await api('/api/settings?serial='+encodeURIComponent($('device').value)+(force?'&fresh=1':''));renderQuickSettings(result.settings);}
  catch(e){$('quick-status').textContent=e.message;notice(e.message,true);}
  finally{quickBusy=false;updateQuickControls();}
}
async function applyQuickSettings(group){
  if(!quickState||quickBusy||uiBusy||quickSerial!==$('device').value)return;
  let desired={};
  if(group==='display'){
    if(quickState.adaptive_brightness!=null)desired.adaptive_brightness=$('quick-auto').checked;
    if(quickState.screen_timeout!=null)desired.screen_timeout=Number($('quick-timeout').value);
    if(!$('quick-auto').checked&&quickState.brightness!=null)desired.brightness=Number($('quick-brightness').value);
  }else if(group==='audio'){
    for(const name of ['media','ring'])if(quickState[name+'_volume'])desired[name+'_volume']=Number($('quick-'+name).value);
    if(quickState.vibrate_when_ringing!=null)desired.vibrate_when_ringing=$('quick-vibrate').checked;
  }else if(group==='power'){
    for(const key of ['fast_charging','super_fast_charging','enhanced_processing'])if(quickState[key]!=null)desired[key]=$(quickFields[key]).checked;
  }
  const changes={};
  for(const [key,value]of Object.entries(desired)){
    const current=key.endsWith('_volume')?quickState[key].value:quickState[key];
    if(current!==value)changes[key]=value;
  }
  if(!Object.keys(changes).length){notice('Không có thay đổi cần áp dụng.');return;}
  quickBusy=true;uiBusy=true;updateControls(deviceReady,devicePaused);$('quick-status').textContent='Đang áp dụng…';
  try{
    const result=await api('/api/settings',{serial:$('device').value,changes});
    renderQuickSettings(result.settings);notice('Đã áp dụng và đọc lại cài đặt điện thoại.');
  }catch(e){$('quick-status').textContent=e.message;notice(e.message,true);}
  finally{quickBusy=false;uiBusy=false;updateControls(deviceReady,devicePaused);}
}
$('quick-settings').addEventListener('toggle',()=>{if($('quick-settings').open)loadQuickSettings();});
$('quick-read').addEventListener('click',()=>loadQuickSettings(true));
$('quick-auto').addEventListener('change',updateQuickControls);
for(const id of ['quick-brightness','quick-media','quick-ring'])$(id).addEventListener('input',quickLabels);
document.querySelectorAll('.quick-apply').forEach(button=>button.addEventListener('click',()=>applyQuickSettings(button.dataset.settings)));
$('device').addEventListener('change',()=>{quickState=null;quickSerial='';updateQuickControls();if($('quick-settings').open)loadQuickSettings();});

$('ai-copy').addEventListener('click',async()=>{
  const task=$('ai-task').value.trim(),feedback=$('ai-feedback');
  if(!task){feedback.textContent='Nhập yêu cầu trước khi sao chép.';$('ai-task').focus();return;}
  const prompt='Thao tác điện thoại qua Android Control. Đọc snapshot mới trước mỗi thao tác; dừng khi màn hình thay đổi ngoài dự kiến. Không gửi tin khi chưa có người nhận và nội dung được xác nhận.\n\nYêu cầu: '+task;
  try{await navigator.clipboard.writeText(prompt);feedback.textContent='Đã chép. Dán vào phiên AI đang dùng để giao việc. Chưa có thao tác nào chạy trên điện thoại.';}
  catch{feedback.textContent='Chrome chưa cho phép sao chép. Hãy chọn nội dung và sao chép thủ công.';}
});

const windowMode=launchParams.get('mode')==='app'?'app':'chrome';
$('switch-window').textContent=windowMode==='app'?'Chuyển sang Chrome ↗':'Chuyển sang app ↗';
$('switch-window').addEventListener('click',async()=>{
  const button=$('switch-window');button.disabled=true;
  try{if(typeof flowBusy!=='undefined'&&(flowBusy||flowRunning))throw new Error('Dừng quy trình trước khi chuyển cửa sổ.');if(typeof fileBusy!=='undefined'&&fileBusy)throw new Error('Chờ chuyển tệp xong trước khi chuyển cửa sổ.');const result=await api('/api/window',{mode:windowMode==='app'?'chrome':'app',serial:$('device').value||''});stopView();notice(result.message);}
  catch(e){notice(e.message,true);}finally{button.disabled=false;refresh();}
});
