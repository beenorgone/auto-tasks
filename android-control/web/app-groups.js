'use strict';
(() => {
  const storageKey='android-control.app-groups.v1';
  const presets=[['Lark','com.larksuite.suite',0],['Zalo số 2','com.zing.zalo','dual'],['Zalo số 1','com.zing.zalo',0],['Telegram','org.telegram.messenger',0],['YouTube','com.google.android.youtube',0],['YT Music','com.google.android.apps.youtube.music',0],['Spotify','com.spotify.music',0]];
  const defaults=()=>[{name:'Chat Apps',apps:presets.slice(0,4).map(([label,packageName,user])=>({label,packageName,user}))},{name:'Media',apps:presets.slice(4).map(([label,packageName,user])=>({label,packageName,user}))}];
  let groups=defaults(),draft=[],ready=false;
  function validate(value){
    if(!Array.isArray(value)||value.length>8)throw Error('Tối đa 8 nhóm.');
    for(const group of value){
      if(typeof group.name!=='string'||!group.name.trim()||group.name.length>40||!Array.isArray(group.apps)||group.apps.length>12)throw Error('Tên nhóm tối đa 40 ký tự, tối đa 12 app mỗi nhóm.');
      for(const app of group.apps)if(typeof app.label!=='string'||!app.label.trim()||app.label.length>40||!/^([A-Za-z][A-Za-z0-9_]*)(\.[A-Za-z0-9_]+)+$/.test(app.packageName)||!(app.user==='dual'||Number.isInteger(app.user)&&app.user>=0&&app.user<=99999))throw Error('Kiểm tra tên app, package và Android user ID (0–99999 hoặc dual).');
    }
    return value;
  }
  try{const saved=localStorage.getItem(storageKey);if(saved)groups=validate(JSON.parse(saved));}catch{ $('app-group-status').textContent='Cấu hình đã lưu không đọc được; đang dùng nhóm mặc định.'; }
  function element(tag,text,className){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(className)node.className=className;return node;}
  function button(text,handler){const node=element('button',text);node.type='button';node.addEventListener('click',handler);return node;}
  function render(){
    const nav=$('app-groups');nav.replaceChildren();
    groups.forEach(group=>{const section=element('div',undefined,'app-group');section.append(element('span',group.name,'app-group-name'));group.apps.forEach(app=>{const node=button(app.label,()=>action('open',{app:app.packageName,user:app.user}));node.dataset.groupApp='';node.disabled=!ready;node.title=`${app.label} · ${app.packageName} · profile ${app.user}`;section.append(node);});nav.append(section);});
    const settings=button('⚙ Nhóm app',async()=>{if(document.fullscreenElement)await document.exitFullscreen();$('app-group-settings').open=true;document.body.classList.remove('tools-hidden');$('toggle-tools').setAttribute('aria-expanded','true');$('toggle-tools').textContent='Ẩn công cụ →';$('app-group-settings').scrollIntoView({block:'nearest'});});settings.className='group-settings-link';nav.append(settings);
  }
  function input(value,label,onChange){const wrap=element('label',label);const field=element('input');field.value=value;field.maxLength=160;field.addEventListener('input',()=>onChange(field.value));wrap.append(field);return wrap;}
  function editor(){
    const root=$('app-group-editor');root.replaceChildren();
    draft.forEach((group,i)=>{
      const box=element('fieldset');box.append(element('legend',`Nhóm ${i+1}`),input(group.name,'Tên nhóm',value=>group.name=value));
      group.apps.forEach((app,j)=>{
        const row=element('div',undefined,'app-editor-row');
        row.append(input(app.label,'Tên nút',value=>app.label=value),input(app.packageName,'Package Android',value=>app.packageName=value),input(app.user,'Android user ID · dual = bản nhân đôi',value=>app.user=value==='dual'?'dual':(/^\d+$/.test(value)?Number(value):null)),button('Xóa app',()=>{group.apps.splice(j,1);editor();}));box.append(row);
      });
      const select=element('select');select.setAttribute('aria-label',`App thêm vào ${group.name}`);presets.forEach(([label],index)=>{const option=element('option',label);option.value=index;select.append(option);});const custom=element('option','App khác…');custom.value='custom';select.append(custom);box.append(select,button('+ Thêm app',()=>{if(group.apps.length>=12)return;const preset=presets[Number(select.value)];const [label,packageName,user]=preset||['App mới','',0];group.apps.push({label,packageName,user});editor();}),button('Xóa nhóm',()=>{draft.splice(i,1);editor();}));root.append(box);
    });
  }
  $('app-group-settings').addEventListener('toggle',()=>{if($('app-group-settings').open){draft=structuredClone(groups);editor();}});
  $('app-group-add').addEventListener('click',()=>{if(draft.length<8){draft.push({name:'Nhóm mới',apps:[]});editor();}});
  $('app-group-save').addEventListener('click',()=>{try{validate(draft);localStorage.setItem(storageKey,JSON.stringify(draft));groups=structuredClone(draft);render();$('app-group-status').textContent='Đã lưu. Chọn app trong nhóm phía trên màn hình để mở.';}catch(error){$('app-group-status').textContent=error.message;}});
  $('app-group-reset').addEventListener('click',()=>{draft=defaults();editor();$('app-group-status').textContent='Đã nạp mặc định vào bản nháp. Bấm Lưu nhóm app để áp dụng.';});
  window.androidAppGroups={sync(value){ready=value;document.querySelectorAll('[data-group-app]').forEach(node=>node.disabled=!ready);}};
  ready=deviceReady&&!devicePaused&&!uiBusy&&!connecting;render();
})();
