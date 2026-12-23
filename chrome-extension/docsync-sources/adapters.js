'use strict';
// Runs in an isolated world in the user's authenticated tab. Only observed DOM controls are used.
async function sourcePage(command,args){
 // Chrome versions differ in how executeScript propagates a rejected promise.
 // Return an explicit envelope to the runner, while keeping direct adapter calls testable.
 if(args.return_errors){try{return {ok:true,value:await sourcePage(command,{...args,return_errors:false})};}catch(error){return {ok:false,error:error.message};}}
 const visible=n=>!!n&&n.getBoundingClientRect().width>0&&n.getBoundingClientRect().height>0;
 if(/too many requests|quá nhiều yêu cầu|tạm thời bị chặn/i.test(document.body?.innerText||document.body?.textContent||'')||[...document.querySelectorAll('iframe[src*="captcha"],input[name*="captcha"],.g-recaptcha')].some(visible))throw new Error('rate_limit');
 const all=(s,root=document)=>[...root.querySelectorAll(s)];
 const one=(s,root=document)=>{const list=all(s,root).filter(visible);if(list.length!==1)throw new Error('coverage');return list[0];};
 const wait=async(fn,ms=20000,reason='coverage')=>{const until=Date.now()+ms;while(Date.now()<until){const result=fn();if(result)return result;await new Promise(r=>setTimeout(r,400));}throw new Error(reason);};
 const click=n=>{if(!visible(n)||n.disabled||n.getAttribute('aria-disabled')==='true')throw new Error('coverage');if(typeof n.click==='function')n.click();else n.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));};
 const iso=(d,m,y)=>{const value=`${y}-${m.padStart(2,'0')}-${d.padStart(2,'0')}`;const dt=new Date(value+'T00:00:00Z');if(Number.isNaN(dt.valueOf())||dt.toISOString().slice(0,10)!==value)throw new Error('coverage');return value;};
 const account=()=>{const list=[...new Set(all('.subaccount-info .subaccount-name').map(n=>n.textContent.trim()))];if(list.length!==1)throw new Error('login');if(list[0]!==args.shop)throw new Error('account');};
 const pickup=()=>all('.messageList [id^="content__"]').flatMap(n=>{const a=all('a[href]',n).filter(a=>/GHTK_bao_cao_van_hanh_va_dong_tien_/.test(a.textContent));return a.map(a=>{const name=a.textContent.match(/GHTK_bao_cao_van_hanh_va_dong_tien_\d{2}_\d{2}_S\d+\.xlsx/)?.[0];const stamp=n.textContent.match(/Báo cáo vận hành và dòng tiền ngày\s+(\d{2})\/(\d{2})\/(\d{4})/);if(!name||!stamp)throw new Error('coverage');const shop=name.match(/_(S\d+)\.xlsx$/)[1];if(shop!==args.shop)throw new Error('account');const url=new URL(a.href);if(url.protocol!=='https:'||url.hostname!=='cache.giaohangtietkiem.vn'||!/^\/d\/[a-f\d]+\.xlsx$/.test(url.pathname))throw new Error('coverage');return {key:'P:'+n.id.replace('content__',''),name,day:iso(stamp[1],stamp[2],stamp[3]),url:a.href};});});
 const payment=()=>all('tbody tr').flatMap(n=>{const key=n.textContent.match(/BC\d+\.S\d+\.\d{6}/)?.[0];if(!key)return [];const [ref,shop,stamp]=key.split('.');if(shop!==args.shop)throw new Error('account');if(all('button',n).filter(b=>b.textContent.trim()==='Xuất excel').length!==1)throw new Error('coverage');return [{key,day:iso(stamp.slice(0,2),stamp.slice(2,4),'20'+stamp.slice(4)),name:''}];});
 if(location.hostname==='banhang.shopee.vn'){
  await wait(()=>all('.subaccount-info .subaccount-name').some(n=>n.textContent.trim()));
  account();
 }
 else if(location.hostname!=='khachhang.giaohangtietkiem.vn'||location.pathname!==new URL(args.url).pathname)throw new Error('login');
 if(command==='paymentMaxPage'){
  let opened=null;
  try{
  let sizes=all('.nft-pagination-options-size-changer').filter(visible);
  if(!sizes.length){
   const footers=all('div,nav,footer').filter(n=>visible(n)&&n.textContent.length<180&&/Hiển thị/.test(n.textContent)&&/trên trang/.test(n.textContent));
   sizes=footers.filter(n=>!footers.some(child=>child!==n&&n.contains(child)));
  }
  if(!sizes.length)return {fixed:true};
  if(sizes.length!==1)throw new Error('coverage:page-size');
  const native=all('select',sizes[0]).filter(visible);
  if(native.length===1){
   const offered=all('option',native[0]).map(n=>({node:n,size:Number(n.textContent.trim())})).filter(n=>Number.isInteger(n.size)&&n.size>0&&!n.node.disabled);
   if(!offered.length)throw new Error('coverage:page-size');
   const max=Math.max(...offered.map(n=>n.size)),chosen=offered.find(n=>n.size===max);
   native[0].value=chosen.node.value;native[0].dispatchEvent(new Event('change',{bubbles:true}));
   await wait(()=>native[0].value===chosen.node.value);await new Promise(r=>setTimeout(r,1200));return {size:max};
  }
  const numeric=n=>/^([0-9]+)(?:\s*\/\s*(?:trang|page))?$/i.test(n.textContent.trim());
  const leaves=root=>{const nodes=all('div,span,button,li',root).filter(n=>visible(n)&&numeric(n));return nodes.filter(n=>!nodes.some(child=>child!==n&&n.contains(child)));};
  let controls=all('.nft-select-selector,[role="combobox"]',sizes[0]).filter(visible).filter(n=>!n.closest('.nft-select-selector')||n.matches('.nft-select-selector'));
  if(!controls.length)controls=leaves(sizes[0]);
  if(controls.length!==1)throw new Error('coverage:page-size-control');
  const before=new Set(leaves(document));click(controls[0]);opened=controls[0];
  const choices=await wait(()=>{
   let options=all('.nft-select-dropdown .nft-select-item-option,[role="listbox"] [role="option"],[role="menu"] [role="menuitem"]').filter(visible);
   if(!options.length){options=leaves(document).filter(n=>!before.has(n)&&!n.closest('table,nav,.nft-pagination'));if(options.length<2)return null;}
   const list=options.map(n=>({node:n,size:Number(n.textContent.trim().match(/^([0-9]+)(?:\s*\/\s*(?:trang|page))?$/i)?.[1])})).filter(x=>Number.isInteger(x.size)&&x.size>0);
   return list.length?list:null;
  },4000,'coverage:page-size-options');
  const max=Math.max(...choices.map(x=>x.size)),choice=choices.filter(x=>x.size===max);if(choice.length!==1)throw new Error('coverage:page-size');
  click(choice[0].node);opened=null;
  await wait(()=>new RegExp('(?:^|\\D)'+max+'(?:\\D|$)').test(sizes[0].textContent.trim()),4000,'coverage:page-size-value');
  await new Promise(r=>setTimeout(r,1200));return {size:max};
  }catch(error){
   if(!/^coverage(?::page-size[-a-z]*)?$/.test(error.message))throw error;
   // Page size is an optimization. Coverage still depends on reading every page.
   if(opened&&visible(opened))click(opened);
   return {unchanged:true,warning:error.message};
  }
 }
 if(command==='paymentMonthInit'){
  if(!/^\d{4}-\d{2}$/.test(args.month))throw new Error('coverage:month');
  const start=args.month+'-01',end=args.month===args.today.slice(0,7)?args.today:new Date(Date.UTC(Number(args.month.slice(0,4)),Number(args.month.slice(5)),0)).toISOString().slice(0,10);
  const modal=()=>{
   const title=all('h1,h2,h3,div,span').find(n=>visible(n)&&n.textContent.trim()==='Tùy chọn khoảng thời gian');
   for(let node=title;node&&node!==document.body;node=node.parentElement){
    if(all('button',node).some(n=>n.textContent.trim()==='Xác nhận'))return node;
   }return null;
  };
  if(!modal()){
   const triggers=all('.tag-filter-content').filter(n=>visible(n)&&!n.textContent.includes('Loại đối soát'));
   if(triggers.length!==1)throw new Error('coverage:month-trigger');click(triggers[0]);
   const choice=await wait(()=>all('.date-time-item').find(n=>visible(n)&&/Tùy chọn/.test(n.textContent)));click(choice);
  }
  await wait(modal,20000,'coverage:month-modal');
  const monthPattern=/^Tháng\s+(\d{1,2})\s*(?:năm\s*)?(\d{4})$/i;
  const header=()=>{
   const nodes=all('button,div,span',modal()).filter(n=>visible(n)&&monthPattern.test(n.textContent.trim()));
   const leaves=nodes.filter(n=>!nodes.some(child=>child!==n&&n.contains(child)));
   if(leaves.length!==1)throw new Error('coverage:month-header');return leaves[0];
  };
  const shown=()=>{const m=header().textContent.trim().match(monthPattern);return m[2]+'-'+m[1].padStart(2,'0');};
  for(let steps=0;shown()!==args.month;steps++){
   if(steps>=36)throw new Error('coverage:month-calendar-limit');
   const before=shown();let nav=header().parentElement,arrows=[];
   while(nav&&nav!==modal()){
    arrows=all('svg',nav).filter(visible);
    if(arrows.length===2)break;
    arrows=all('button,[role="button"]',nav).filter(n=>visible(n)&&!monthPattern.test(n.textContent.trim()));
    if(arrows.length===2)break;
    nav=nav.parentElement;
   }
   if(arrows.length!==2)throw new Error('coverage:month-arrows');
   click(arrows[before>args.month?0:1]);await wait(()=>shown()!==before,20000,'coverage:month-navigation');
  }
  const dayNode=stamp=>{
   if(shown()!==stamp.slice(0,7))throw new Error('coverage:month-calendar');
   const candidates=all('button,div,span,td',modal()).filter(n=>visible(n)&&/^\d{1,2}$/.test(n.textContent.trim()));
   const cells=candidates.filter(n=>!candidates.some(child=>child!==n&&n.contains(child)));
   const first=cells.findIndex(n=>n.textContent.trim()==='1');
   const count=new Date(Date.UTC(Number(stamp.slice(0,4)),Number(stamp.slice(5,7)),0)).getUTCDate();
   if(cells.length<28||cells.length>49||first<0||first>6||Array.from({length:count},(_,i)=>cells[first+i]?.textContent.trim()===String(i+1)).some(valid=>!valid))throw new Error('coverage:month-days');
   return cells[first+Number(stamp.slice(8))-1];
  };
  // The visible calendar is a day grid, not a pair of date inputs.
  for(const stamp of [start,end]){
   const before=dayNode(stamp).parentElement.outerHTML;click(dayNode(stamp));
   await wait(()=>dayNode(stamp).parentElement.outerHTML!==before,20000,'coverage:month-selection');
  }
  const apply=all('button',modal()).filter(n=>visible(n)&&n.textContent.trim()==='Xác nhận');
  if(apply.length!==1)throw new Error('coverage:month-apply');
  await wait(()=>!apply[0].disabled&&apply[0].getAttribute('aria-disabled')!=='true',20000,'coverage:month-confirm');click(apply[0]);
  await new Promise(r=>setTimeout(r,1500));
  if(all('[class*="spin-spinning"]').some(visible))await wait(()=>!all('[class*="spin-spinning"]').some(visible));
  const rows=payment();if(rows.some(r=>r.day<start||r.day>end))throw new Error('coverage:month-filter');
  if(!rows.length&&!all('.nft-empty').some(visible))throw new Error('coverage:month-empty');
  return {start,end};
 }
 if(command==='pickupScan'){
  await wait(()=>document.querySelector('.messageList [id^="content__"]'));
  const map=new Map();let stalled=0;
  for(let i=0;i<100;i++){
   const rows=pickup();rows.forEach(r=>map.set(r.key,r));
   if(rows.some(r=>r.day<=args.first_day))return [...map.values()].filter(r=>r.day>=args.first_day&&r.day<=args.today);
   const list=one('.messageList');const before=rows.map(r=>r.key).join(',');list.scrollTop=0;list.dispatchEvent(new Event('scroll'));
   await new Promise(r=>setTimeout(r,1200));const after=pickup().map(r=>r.key).join(',');stalled=before===after?stalled+1:0;
   if(stalled>=3)throw new Error('coverage');
  }throw new Error('coverage');
 }
 if(command==='pickupFind'){const rows=pickup().filter(r=>r.key===args.key);if(rows.length!==1)throw new Error('coverage');return rows[0];}
 if(command==='paymentInit'){
  await wait(()=>payment().length);
  // Remove the default 30-day restriction using the actual GHTK date control.
  const trigger=all('.tag-filter-content').filter(n=>/30 ngày trước|Thời gian đăng đơn|Hôm nay|Hôm qua|Tháng/.test(n.textContent)&&!n.textContent.includes('Loại đối soát'));
  if(trigger.length!==1)throw new Error('coverage');click(trigger[0]);
  const choice=await wait(()=>all('.date-time-item').find(n=>n.textContent.trim()==='Tất cả'&&visible(n)));click(choice);
  await new Promise(r=>setTimeout(r,1800));
  // Close only the date menu, if it remains open.
  if(visible(choice))click(trigger[0]);
  return true;
 }
 if(command==='paymentPage'){
  await wait(()=>payment().length||(args.month&&all('.nft-empty').some(visible)));
  if(all('[class*="spin-spinning"]').some(visible))throw new Error('coverage');
  if(args.month&&!payment().length)return {rows:[],next:false,page:'1'};
  const next=one('li[title="Trang Kế"]');const active=all('li.nft-pagination-item-active').map(n=>n.textContent.trim());
  return {rows:payment(),next:next.getAttribute('aria-disabled')!=='true'&&!next.classList.contains('nft-pagination-disabled'),page:active.join(',')};
 }
 if(command==='paymentNext'||command==='paymentMove'){
  const before=payment().map(r=>r.key).join(',');click(one(args.direction==='prev'?'li[title="Trang Trước"] button':'li[title="Trang Kế"] button'));
  await wait(()=>payment().length&&payment().map(r=>r.key).join(',')!==before);await new Promise(r=>setTimeout(r,600));return true;
 }
 if(command==='paymentExport'){
  const matches=all('tbody tr').filter(n=>n.textContent.includes(args.key));if(matches.length!==1)throw new Error('coverage');
  const b=all('button',matches[0]).filter(n=>n.textContent.trim()==='Xuất excel');if(b.length!==1)throw new Error('coverage');click(b[0]);return true;
 }
 const reports=()=>all('.eds-table__main-body tbody tr').flatMap(n=>{const cells=all('td',n);if(cells.length<4)return [];return [{stamp:cells[1].textContent.trim(),shop:cells[2].textContent.trim(),name:cells[3].textContent.trim()}];});
 if(command==='shopeeBaseline'){await wait(()=>document.querySelector('.eds-table'));return reports();}
 if(command==='shopeeExport'){
  await wait(()=>document.querySelector('button.export-with-modal'));
  click(one('button.export-with-modal'));
  const modal=await wait(()=>all('.eds-modal__content').find(n=>visible(n)&&n.textContent.includes('Xuất Tất cả Đơn hàng')));
  click(one('.eds-date-picker__input .eds-selector__inner',modal));
  const [year,month,day]=args.today.split('-');
  const current=()=>all('.eds-date-picker-panel__date').filter(n=>visible(n)&&all('.eds-picker-header__label',n).some(x=>x.textContent.trim()==='Tháng '+Number(month))&&all('.eds-picker-header__label',n).some(x=>x.textContent.trim()===year));
  await wait(()=>current().length===1);
  const choose=number=>{const nodes=all('.eds-date-table__cell-inner.normal',current()[0]).filter(n=>n.textContent.trim()===String(number)&&!n.classList.contains('disabled'));if(nodes.length!==1)throw new Error('coverage');click(nodes[0]);};
  choose(1);await new Promise(r=>setTimeout(r,250));choose(Number(day));
  await new Promise(r=>setTimeout(r,350));
  const expected=[`${year}/${month}/01`,`${year}/${month}/${day}`];const range=one('.eds-date-picker__input',modal).textContent;
  if(!expected.every(v=>range.includes(v)))throw new Error('coverage');
  const buttons=all('button',modal).filter(n=>visible(n)&&n.textContent.trim()==='Xuất');if(buttons.length!==1)throw new Error('coverage');click(buttons[0]);return true;
 }
 if(command==='shopeeDownload'){
  // Reload completion does not imply that Shopee's asynchronous report table is ready.
  await wait(()=>document.querySelector('.eds-table'));
  const rows=reports();const candidates=rows.map((r,i)=>({...r,index:i})).filter(r=>r.name===args.name&&r.shop===args.shop&&!args.baseline.some(b=>b.stamp===r.stamp&&b.name===r.name&&b.shop===r.shop));
  if(!candidates.length)return false;
  if(candidates.length!==1)throw new Error('coverage:shopee-report-ambiguous');
  // Check the selected row in each body. Other rows may already have download buttons
  // while this report is still generating. Fixed columns can duplicate main-body controls.
  const buttons=all('.eds-table__body').flatMap(table=>{
   const tableRows=all('tbody tr',table);
   if(tableRows.length!==rows.length)return [];
   return all('button',tableRows[candidates[0].index]).filter(b=>b.textContent.trim()==='Tải về'&&visible(b)&&!b.disabled&&b.getAttribute('aria-disabled')!=='true');
  });
  if(!buttons.length)return false;
  if(buttons.length===1){click(buttons[0]);return true;}
  // Prefer Shopee's dedicated fixed-right operation column, only if unambiguous.
  const fixed=buttons.filter(b=>b.closest('.eds-table__fixed-right'));
  if(fixed.length!==1)throw new Error('coverage:shopee-download-ambiguous');
  click(fixed[0]);return true;
 }
 throw new Error('coverage');
}

// Read only the carrier file table; no file retrieval, POST, payment or order actions.
function eimSourcePage(expectedPage,mode='inventory',returnErrors=false){
 if(returnErrors){try{return {ok:true,value:eimSourcePage(expectedPage,mode,false)};}catch(error){return {ok:false,error:error.message};}}
 const url=new URL(location.href),fail=()=>{throw new Error('coverage:eim');};
 const visible=node=>{const rect=node.getBoundingClientRect();return rect.width>0&&rect.height>0&&getComputedStyle(node).visibility!=='hidden';};
 if(/\/(?:wp-login\.php|login|dang-nhap)\/?$/.test(url.pathname)||[...document.querySelectorAll('#loginform,input[type="password"]')].some(visible))throw new Error('login');
 if(url.origin!=='https://ivarvietnam.com'||url.pathname!=='/vanhanh/'||url.searchParams.get('eim_view')!=='eim-carrier')throw new Error('coverage:eim-route');
 if(['eim_report_q_carrier_delivery','eim_report_f_carrier_delivery'].some(k=>url.searchParams.get(k)))fail();
 if(mode==='max'){
  const choices=[...document.querySelectorAll('.eim-report-page-size select option')].map(n=>({size:Number(n.textContent.trim()),url:n.value})).filter(n=>Number.isInteger(n.size)&&n.size>0).sort((a,b)=>b.size-a.size);
  if(!choices.length)return {pageSizeUrl:location.href};
  let target;try{target=new URL(choices[0].url,location.href);}catch{return {pageSizeUrl:location.href,warning:'coverage:eim-page-size-url'};}
  if(target.origin!==url.origin||target.pathname!==url.pathname||target.searchParams.get('eim_view')!=='eim-carrier')return {pageSizeUrl:location.href,warning:'coverage:eim-page-size-url'};
  target.searchParams.set('eim_step','files');
  target.searchParams.set('eim_report_page_carrier_delivery','1');return {pageSizeUrl:target.href};
 }
 const tables=[...document.querySelectorAll('table.eim-rtable')];
 if(tables.length===0){
  if(expectedPage===1&&document.body.textContent.includes('Chưa có file đối soát nào.'))return {page:1,pages:1,names:[]};
  fail();
 }
 if(tables.length!==1||!tables[0].textContent.includes('Thanh toán'))fail();
 const rows=[...tables[0].querySelectorAll('tbody tr[data-report-id]')];if(!rows.length)fail();
 const names=rows.map(row=>{const n=row.querySelector('.eim-rt-file');if(!n)fail();return n.getAttribute('title')||n.textContent.trim();});
 const indicators=[...document.querySelectorAll('.eim-report-pager .displaying-num')].map(n=>n.textContent.trim());
 let page=1,pages=1;
 if(indicators.length){
  if(new Set(indicators).size!==1)fail();
  const match=indicators[0].match(/^Trang (\d+) \/ (\d+)$/);if(!match)fail();
  page=Number(match[1]);pages=Number(match[2]);
 }
 if(page!==expectedPage||pages<page)fail();
 return {page,pages,names};
}
