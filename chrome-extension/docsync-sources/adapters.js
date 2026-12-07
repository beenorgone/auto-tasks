'use strict';
// Runs in an isolated world in the user's authenticated tab. Only observed DOM controls are used.
async function sourcePage(command,args){
 const visible=n=>!!n&&n.getBoundingClientRect().width>0&&n.getBoundingClientRect().height>0;
 const all=(s,root=document)=>[...root.querySelectorAll(s)];
 const one=(s,root=document)=>{const list=all(s,root).filter(visible);if(list.length!==1)throw new Error('coverage');return list[0];};
 const wait=async(fn,ms=20000)=>{const until=Date.now()+ms;while(Date.now()<until){const result=fn();if(result)return result;await new Promise(r=>setTimeout(r,400));}throw new Error('coverage');};
 const click=n=>{if(!visible(n)||n.disabled||n.getAttribute('aria-disabled')==='true')throw new Error('coverage');n.click();};
 const iso=(d,m,y)=>{const value=`${y}-${m.padStart(2,'0')}-${d.padStart(2,'0')}`;const dt=new Date(value+'T00:00:00Z');if(Number.isNaN(dt.valueOf())||dt.toISOString().slice(0,10)!==value)throw new Error('coverage');return value;};
 const account=()=>{const list=[...new Set(all('.subaccount-info .subaccount-name').map(n=>n.textContent.trim()))];if(list.length!==1)throw new Error('login');if(list[0]!==args.shop)throw new Error('account');};
 const pickup=()=>all('.messageList [id^="content__"]').flatMap(n=>{const a=all('a[href]',n).filter(a=>/GHTK_bao_cao_van_hanh_va_dong_tien_/.test(a.textContent));return a.map(a=>{const name=a.textContent.match(/GHTK_bao_cao_van_hanh_va_dong_tien_\d{2}_\d{2}_S\d+\.xlsx/)?.[0];const stamp=n.textContent.match(/Báo cáo vận hành và dòng tiền ngày\s+(\d{2})\/(\d{2})\/(\d{4})/);if(!name||!stamp)throw new Error('coverage');const shop=name.match(/_(S\d+)\.xlsx$/)[1];if(shop!==args.shop)throw new Error('account');const url=new URL(a.href);if(url.protocol!=='https:'||url.hostname!=='cache.giaohangtietkiem.vn'||!/^\/d\/[a-f\d]+\.xlsx$/.test(url.pathname))throw new Error('coverage');return {key:'P:'+n.id.replace('content__',''),name,day:iso(stamp[1],stamp[2],stamp[3]),url:a.href};});});
 const payment=()=>all('tbody tr').flatMap(n=>{const key=n.textContent.match(/BC\d+\.S\d+\.\d{6}/)?.[0];if(!key)return [];const [ref,shop,stamp]=key.split('.');if(shop!==args.shop)throw new Error('account');if(all('button',n).filter(b=>b.textContent.trim()==='Xuất excel').length!==1)throw new Error('coverage');return [{key,day:iso(stamp.slice(0,2),stamp.slice(2,4),'20'+stamp.slice(4)),name:''}];});
 if(location.hostname==='banhang.shopee.vn'){
  await wait(()=>all('.subaccount-info .subaccount-name').some(n=>n.textContent.trim()));
  account();
 }
 else if(location.hostname!=='khachhang.giaohangtietkiem.vn'||location.pathname!==new URL(args.url).pathname)throw new Error('login');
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
  await wait(()=>payment().length);
  if(all('[class*="spin-spinning"]').some(visible))throw new Error('coverage');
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
