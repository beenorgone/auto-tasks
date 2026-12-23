'use strict';
(() => {
  let floating=null,floatingCanvas=null,floatingContext=null,legacyVideo=null,legacyStream=null,opening=false,pcAudio=false,audioBusy=false;
  let soundButton=null,desktopSupport=null,desktopChecking=true;
  // Chromium Document PiP uses the opener title; GNOME's pinning extension
  // recognizes the standard video PiP title. Prefer that path on GNOME/Wayland.
  const hasDocumentPiP=()=>!desktopSupport?.required&&typeof window.documentPictureInPicture?.requestWindow==='function';
  const supported=()=>hasDocumentPiP()||!!(document.pictureInPictureEnabled&&HTMLVideoElement.prototype.requestPictureInPicture&&canvas.captureStream);
  const isOpen=()=>!!(floating&&!floating.closed)||!!(legacyVideo&&document.pictureInPictureElement===legacyVideo);
  function sync(){
    const active=isOpen(),ready=!!streaming();
    $('pip-toggle').disabled=opening||desktopChecking||!supported()||(!ready&&!active);
    $('pip-toggle').textContent=active?'▣ Đóng PiP':'▣ PiP';
    $('pip-toggle').setAttribute('aria-pressed',String(active));
    $('audio-toggle').disabled=audioBusy||!ready;
    $('audio-toggle').textContent=audioBusy?'Đang chuyển âm thanh…':pcAudio?'Trả âm thanh về điện thoại':'Nghe trên máy tính';
    $('audio-toggle').setAttribute('aria-pressed',String(pcAudio));
    if(soundButton){soundButton.disabled=audioBusy||!ready;soundButton.textContent=pcAudio?'Âm: máy tính':'Âm: điện thoại';}
    if(!supported())$('pip-status').textContent='Trình duyệt này chưa hỗ trợ PiP. Dùng Chrome mới trên máy tính.';
  }
  async function checkDesktopPin(){
    try{
      const state=await api('/api/pip-desktop');desktopSupport=state;
      if(!isOpen())return;
      const message=state.required?(state.ready?'Hỗ trợ ghim PiP trên cùng đã bật.':'GNOME chưa bật ghim PiP. Cài PiP on top trong thiết lập máy tính; tạm thời dùng menu cửa sổ → Luôn ở trên cùng.'):'PiP đang mở; vị trí nổi do hệ thống cửa sổ quản lý.';
      $('pip-status').textContent=message+' Giữ app gốc mở khi làm việc.';
      if(floating&&!floating.closed){const hint=floating.document.querySelector('p');if(hint)hint.textContent=state.required&&!state.ready?'Chưa bật ghim · Menu cửa sổ → Luôn ở trên cùng':'PiP · Giữ app gốc mở · Video DRM có thể hiện đen.';}
    }catch{if(isOpen())$('pip-status').textContent='PiP đang mở. Chưa xác nhận hỗ trợ ghim; nếu bị che, chọn menu cửa sổ → Luôn ở trên cùng.';}
  }
  function audioState(enabled){
    if(audioBusy)return;
    const previous=pcAudio;pcAudio=!!enabled;
    if(previous!==pcAudio)$('audio-status').textContent=pcAudio?'Đang chuyển âm thanh điện thoại sang máy tính; loa điện thoại có thể im lặng.':'Âm thanh đang phát trên điện thoại. Chỉ chuyển khi bạn bật.';
    sync();
  }
  async function toggleAudio(){
    if(audioBusy||!streaming())return;
    audioBusy=true;sync();
    try{
      const result=await api('/api/audio',{serial:$('device').value,enabled:!pcAudio});
      pcAudio=!!result.enabled;
      $('audio-status').textContent=pcAudio?'Đã bật chuyển âm thanh sang máy tính. Âm thanh của toàn điện thoại có thể được phát; loa điện thoại sẽ im lặng.':'Đã trả âm thanh về điện thoại.';
    }catch(e){$('audio-status').textContent=e.message;notice(e.message,true);}
    finally{audioBusy=false;sync();}
  }
  function cleanupLegacy(){
    const video=legacyVideo;legacyVideo=null;
    if(legacyStream){for(const track of legacyStream.getTracks())track.stop();legacyStream=null;}
    if(video){video.pause();video.srcObject=null;video.remove();}
  }
  function close(){
    if(floating&&!floating.closed)floating.close();
    floating=null;floatingCanvas=null;floatingContext=null;soundButton=null;
    if(legacyVideo&&document.pictureInPictureElement===legacyVideo){document.exitPictureInPicture().catch(()=>{});}
    cleanupLegacy();sync();
  }
  function frame(source){
    if(!floating||floating.closed||!floatingContext)return;
    const width=source.displayWidth||source.width,height=source.displayHeight||source.height;
    if(!width||!height)return;
    try{
      if(floatingCanvas.width!==width)floatingCanvas.width=width;
      if(floatingCanvas.height!==height)floatingCanvas.height=height;
      floatingContext.drawImage(source,0,0);
    }catch{close();$('pip-status').textContent='Không vẽ được video nổi. Bấm PiP để thử lại.';}
  }
  function button(doc,label,handler,title=''){
    const el=doc.createElement('button');el.type='button';el.textContent=label;el.title=title;el.addEventListener('click',handler);return el;
  }
  async function open(){
    if(opening)return;
    if(isOpen()){close();$('pip-status').textContent='Đã đóng PiP. Màn hình chính vẫn hoạt động.';return;}
    if(!streaming()||canvas.hidden){notice('Mở màn hình điện thoại trước khi bật PiP.',true);return;}
    if(!supported()){sync();return;}
    opening=true;sync();
    try{
      // Must be the first awaited operation to preserve the click's user activation.
      if(hasDocumentPiP()){
        const aspect=canvas.width/canvas.height;
        const width=aspect>1?560:320,height=Math.round(Math.min(700,width/aspect+112));
        const pip=await window.documentPictureInPicture.requestWindow({width,height});
        if(!streaming()){pip.close();return;}
        floating=pip;
        const doc=pip.document;doc.documentElement.lang='vi';doc.title='Android Control - PiP';
        const stylesheet=doc.createElement('link');stylesheet.rel='stylesheet';stylesheet.href=new URL('/pip.css',location.href).href;doc.head.append(stylesheet);
        const icon=doc.createElement('link');icon.rel='icon';icon.href=new URL('/icon-192.png',location.href).href;doc.head.append(icon);
        const header=doc.createElement('header');
        const title=doc.createElement('strong');title.textContent='Android Control';header.append(title);
        header.append(button(doc,'Về app',()=>{window.focus();close();},'Quay về cửa sổ điều khiển'));
        const stage=doc.createElement('main');floatingCanvas=doc.createElement('canvas');floatingCanvas.setAttribute('aria-label','Màn hình điện thoại trực tiếp; dùng nút bên dưới để điều khiển video');
        floatingContext=floatingCanvas.getContext('2d',{alpha:false});stage.append(floatingCanvas);
        const controls=doc.createElement('nav');controls.setAttribute('aria-label','Điều khiển video điện thoại');
        controls.append(button(doc,'▶ / Ⅱ',()=>{if(streaming())send({type:'key',key:'media_play_pause'});},'Phát / tạm dừng video trên điện thoại'));
        controls.append(button(doc,'Âm −',()=>{if(streaming())send({type:'key',key:'volume_down'});}));
        controls.append(button(doc,'Âm +',()=>{if(streaming())send({type:'key',key:'volume_up'});}));
        soundButton=button(doc,'Âm: điện thoại',toggleAudio,'Bật/tắt chuyển âm thanh sang máy tính');controls.append(soundButton);
        const hint=doc.createElement('p');hint.textContent='Giữ app gốc mở · Video DRM có thể hiện đen.';
        doc.body.replaceChildren(header,stage,controls,hint);
        pip.addEventListener('pagehide',()=>{
          if(floating!==pip)return;
          floating=null;floatingCanvas=null;floatingContext=null;soundButton=null;
          $('pip-status').textContent='Đã đóng PiP. Màn hình chính vẫn hoạt động.';sync();
        },{once:true});
        frame(canvas);
      }else{
        // Older browsers can display the existing canvas through video PiP.
        const video=document.createElement('video');legacyVideo=video;video.muted=true;video.playsInline=true;video.hidden=true;
        legacyStream=canvas.captureStream(30);video.srcObject=legacyStream;document.body.append(video);
        video.addEventListener('leavepictureinpicture',()=>{if(legacyVideo===video){cleanupLegacy();sync();}},{once:true});
        await video.play();await video.requestPictureInPicture();
        if(!streaming()){close();return;}
      }
      $('pip-status').textContent='PiP đang mở. Đang kiểm tra khả năng ghim trên cùng…';
      checkDesktopPin();
    }catch(e){
      close();const message=e.name==='NotAllowedError'?'Chrome chưa cho mở PiP. Bấm lại nút PiP trực tiếp trên trang.':'Không mở được PiP: '+e.message;
      $('pip-status').textContent=message;notice(message,true);
    }finally{opening=false;sync();}
  }
  window.androidPip={frame,sync,audioState,stop(){close();pcAudio=false;sync();}};
  $('pip-toggle').addEventListener('click',open);
  $('audio-toggle').addEventListener('click',toggleAudio);
  window.addEventListener('pagehide',close);
  api('/api/pip-desktop').then(state=>{desktopSupport=state;}).catch(()=>{
    // A stale server must not silently claim desktop pinning is ready.
    desktopSupport={required:/Linux/.test(navigator.platform),ready:false};
  }).finally(()=>{desktopChecking=false;sync();});
  sync();
})();
