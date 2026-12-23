const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require('jsdom');
const adapter=fs.readFileSync('chrome-extension/docsync-sources/adapters.js','utf8');
function page(html,url){const dom=new JSDOM(html,{url,runScripts:'outside-only'});dom.window.HTMLElement.prototype.getBoundingClientRect=function(){return {width:100,height:30};};dom.window.setTimeout=fn=>setTimeout(fn,0);dom.window.eval(adapter+'\nwindow.sourcePage=sourcePage;window.eimSourcePage=eimSourcePage;');return dom.window;}
const args={shop:'S12734516',first_day:'2026-11-30',today:'2026-12-03',url:'https://khachhang.giaohangtietkiem.vn/web/chat-order/t/8907446466677520402_31'};
test('EIM inventory asserts actual pagination and refuses filtered or login pages',()=>{
 const url='https://ivarvietnam.com/vanhanh/?eim_view=eim-carrier&eim_step=files&eim_report_page_carrier_delivery=2';
 const w=page('<div class="eim-report-pager"><span class="displaying-num">Trang 2 / 3</span></div><table class="eim-rtable"><thead><tr><th>Thanh toán</th></tr></thead><tbody><tr data-report-id="7"><td><a class="eim-rt-file" title="exact.xlsx">short</a></td></tr></tbody></table>',url);

 const result=w.eimSourcePage(2);assert.deepEqual(Array.from(result.names),['exact.xlsx']);assert.equal(result.pages,3);
 assert.throws(()=>w.eimSourcePage(1),/coverage/);
 w.history.replaceState({},'',url+'&eim_report_f_carrier_delivery=review');assert.throws(()=>w.eimSourcePage(2),/coverage/);
 w.history.replaceState({},'',url);w.document.body.innerHTML='<form id="loginform"></form>';assert.throws(()=>w.eimSourcePage(2),/login/);w.close();
});
test('source stops on throttling before clicking export',async()=>{
 const w=page('<p>Too many requests</p><button>Xuất excel</button>',args.url);
 await assert.rejects(()=>w.sourcePage('paymentExport',args),/rate_limit/);w.close();
});
test('EIM chooses the largest offered file page size and keeps its validated URL',()=>{
 const url='https://ivarvietnam.com/vanhanh/?eim_view=eim-carrier&eim_step=files';
 const w=page(`<div class="eim-report-page-size"><select><option value="${url}&amp;eim_report_pp_carrier_delivery=10">10</option><option value="${url}&amp;eim_report_pp_carrier_delivery=100">100</option></select></div>`,url);
 const result=w.eimSourcePage(1,'max');const chosen=new URL(result.pageSizeUrl);assert.equal(chosen.searchParams.get('eim_report_pp_carrier_delivery'),'100');assert.equal(chosen.searchParams.get('eim_report_page_carrier_delivery'),'1');w.close();
});
test('EIM page-size links can omit the optional files-step parameter',()=>{
 const url='https://ivarvietnam.com/vanhanh/?eim_view=eim-carrier&eim_step=files';
 const w=page('<div class="eim-report-page-size"><select><option value="/vanhanh/?eim_view=eim-carrier&amp;eim_report_pp_carrier_delivery=100">100</option></select></div>',url);
 const result=w.eimSourcePage(1,'max',true);assert.equal(result.ok,true);const selected=new URL(result.value.pageSizeUrl);
 assert.equal(selected.searchParams.get('eim_step'),'files');assert.equal(selected.searchParams.get('eim_report_pp_carrier_delivery'),'100');w.close();
});
test('invalid EIM size link keeps the current URL while login failures remain fatal',()=>{
 const url='https://ivarvietnam.com/vanhanh/?eim_view=eim-carrier&eim_step=files';
 const w=page('<div class="eim-report-page-size"><select><option value="https://other.example/">100</option></select></div>',url);
 const result=w.eimSourcePage(1,'max',true);assert.equal(result.ok,true);assert.equal(result.value.pageSizeUrl,url);assert.match(result.value.warning,/page-size/);
 w.document.body.innerHTML='<form id="loginform"></form>';const denied=w.eimSourcePage(1,'max',true);assert.equal(denied.ok,false);assert.equal(denied.error,'login');w.close();
});
test('hidden login widgets do not reject the authenticated EIM file table',()=>{
 const url='https://ivarvietnam.com/vanhanh/?eim_view=eim-carrier&eim_step=files';
 const w=page('<form id="loginform" style="display:none"><input type="password"></form><table class="eim-rtable"><thead><tr><th>Thanh toán</th></tr></thead><tbody><tr data-report-id="7"><td><a class="eim-rt-file">report.xlsx</a></td></tr></tbody></table>',url);
 for(const node of w.document.querySelectorAll('#loginform,input[type="password"]'))node.getBoundingClientRect=()=>({width:0,height:0});
 const result=w.eimSourcePage(1,'inventory',true);assert.equal(result.ok,true);assert.equal(result.value.names[0],'report.xlsx');w.close();
});
test('an unexpected EIM route is a route error, not an authentication assertion',()=>{
 const w=page('<p>File list</p>','https://ivarvietnam.com/vanhanh/?eim_view=other');
 const result=w.eimSourcePage(1,'max',true);assert.equal(result.ok,false);assert.equal(result.error,'coverage:eim-route');w.close();
});
test('GHTK selects the largest actual page-size option before scanning',async()=>{
 const url='https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat';
 const w=page('<div class="nft-pagination-options-size-changer"><div class="nft-select-selector">10 / trang</div></div><div class="nft-select-dropdown"><div class="nft-select-item-option">20 / trang</div><div id="maximum" class="nft-select-item-option">100 / trang</div></div>',url);
 w.document.querySelector('#maximum').onclick=()=>{w.document.querySelector('.nft-select-selector').textContent='100 / trang';};
 assert.equal((await w.sourcePage('paymentMaxPage',{...args,url})).size,100);w.close();
});
test('GHTK plain footer dropdown selects the largest newly displayed option',async()=>{
 const url='https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat';
 const w=page('<footer>Hiển thị <button id="size">25</button> trên trang</footer>',url);
 w.document.querySelector('#size').onclick=()=>{
  const menu=w.document.createElement('div');menu.id='options';
  for(const size of [25,50,100]){const item=w.document.createElement('div');item.textContent=size;item.onclick=()=>{w.document.querySelector('#size').textContent=size;menu.remove();};menu.appendChild(item);}w.document.body.appendChild(menu);
 };
 assert.equal((await w.sourcePage('paymentMaxPage',{...args,url})).size,100);assert.equal(w.document.querySelector('#size').textContent,'100');w.close();
});
test('unavailable page-size control preserves pagination instead of failing the acquisition',async()=>{
 const url='https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat';
 const w=page('<footer>Hiển thị <button disabled>25</button> trên trang</footer>',url);
 const result=await w.sourcePage('paymentMaxPage',{...args,url});assert.equal(result.unchanged,true);assert.equal(result.warning,'coverage');w.close();
});
test('serialized adapter preserves the real failure reason across the Chrome script boundary',async()=>{
 const w=page('<p>Too many requests</p>',args.url);
 const standalone=w.eval('('+w.sourcePage.toString()+')');
 const result=await standalone('paymentMaxPage',{...args,return_errors:true});assert.equal(result.ok,false);assert.equal(result.error,'rate_limit');w.close();
});
test('runner unwraps adapter results and preserves specific coverage failures',async()=>{
 const vm=require('node:vm');
 const code=fs.readFileSync('chrome-extension/docsync-sources/runner.js','utf8').split('(async()=>{')[0];
 let reply={ok:true,value:{unchanged:true,warning:'coverage:page-size-control'}},requested;
 const context=vm.createContext({document:{querySelector:()=>({textContent:''})},location:{hash:'#run'},URL,Date,setTimeout,sourcePage:()=>{},
  chrome:{storage:{session:{get:async()=>({})}},tabs:{get:async()=>({url:'https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat'})},scripting:{executeScript:async params=>{requested=params;return [{result:reply}];}},downloads:{onDeterminingFilename:{addListener(){}}}}});
 vm.runInContext(code,context);
 assert.equal((await vm.runInContext("page('paymentMaxPage')",context)).unchanged,true);assert.equal(requested.args[1].return_errors,true);
 reply={ok:false,error:'coverage:month-header'};await assert.rejects(()=>vm.runInContext("page('paymentMonthInit')",context),/coverage:month-header/);
});
function calendarPage(extra=''){
 const url='https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat';
 const w=page('<section id="modal"><h3>Tùy chọn khoảng thời gian</h3><div id="navigation"><svg id="prev"></svg><span id="month">Tháng 12 2026</span><svg id="next"></svg></div><div id="days"></div><button id="confirm" disabled>Xác nhận</button></section><div class="nft-empty"></div>'+extra,url);
 w.SVGElement.prototype.getBoundingClientRect=()=>({width:16,height:16});
 let month=11,year=2026;w.chosen=[];w.confirmed=0;w.moves=0;
 const draw=()=>{
  w.document.querySelector('#month').textContent=`Tháng ${month+1} ${year}`;
  const days=w.document.querySelector('#days');days.innerHTML='';
  const first=new Date(Date.UTC(year,month,1)),offset=first.getUTCDay();
  for(let i=0;i<42;i++){
   const stamp=new Date(Date.UTC(year,month,1-offset+i)),day=stamp.getUTCDate();
   const cell=w.document.createElement('div'),label=w.document.createElement('span');label.textContent=day;
   cell.appendChild(label);days.appendChild(cell);
   label.onclick=()=>{cell.className='selected';w.chosen.push(stamp.toISOString().slice(0,10));w.document.querySelector('#confirm').disabled=w.chosen.length<2;};
  }
 };
 w.document.querySelector('#prev').onclick=()=>{if(--month<0){month=11;year--;}w.moves++;draw();};
 w.document.querySelector('#next').onclick=()=>{if(++month>11){month=0;year++;}w.moves++;draw();};
 w.document.querySelector('#confirm').onclick=()=>{w.confirmed++;w.document.querySelector('#modal').remove();};draw();
 return w;
}
test('screenshot calendar selects December in previous year without date inputs or next-month duplicates',async()=>{
 const w=calendarPage(),url=w.location.href;
 const result=await w.sourcePage('paymentMonthInit',{...args,url,month:'2025-12'});
 assert.equal(result.end,'2025-12-31');assert.equal(w.moves,12);assert.deepEqual(w.chosen,['2025-12-01','2025-12-31']);assert.equal(w.confirmed,1);w.close();
});
test('screenshot calendar bounds current month to today and rejects out-of-month sessions',async()=>{
 const w=calendarPage('<table><tbody><tr><td>BC1000.S12734516.010126</td><td><button>Xuất excel</button></td></tr></tbody></table>'),url=w.location.href;
 await assert.rejects(()=>w.sourcePage('paymentMonthInit',{...args,url,month:'2026-12'}),/coverage:month-filter/);
 assert.deepEqual(w.chosen,['2026-12-01','2026-12-03']);w.close();
});
test('custom GHTK footer chooses maximum native page size instead of treating it as fixed',async()=>{
 const url='https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat';
 const w=page('<footer>Hiển thị <select><option>25</option><option>50</option><option>100</option></select> trên trang</footer>',url);
 assert.equal((await w.sourcePage('paymentMaxPage',{...args,url})).size,100);assert.equal(w.document.querySelector('select').value,'100');w.close();
});
test('known EIM filename cancels only the attributed export and records a skip',async()=>{
 const vm=require('node:vm'),events={addListener(){}};let cancelled=null;
 const code=fs.readFileSync('chrome-extension/docsync-sources/runner.js','utf8').split('(async()=>{')[0];
 const context=vm.createContext({document:{querySelector:()=>({})},location:{hash:'#run'},URL,Date,setTimeout,
  chrome:{storage:{session:{get:async()=>({})}},downloads:{onDeterminingFilename:events,cancel:async id=>{cancelled=id;}}}});
 vm.runInContext(code,context);
 const name='bien_ban_doi_soat_S12734516_TA_1793555058_897.xlsx';
 context.name=name;context.item={id:12,startTime:new Date().toISOString(),filename:name,referrer:'https://khachhang.giaohangtietkiem.vn/'};context.suggest=()=>{};
 vm.runInContext("job={backfill_id:'task'};eimNames=new Set([name]);pendingDownload={started:0,referrer:'https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat',pattern:/^bien_ban_/,id:null};determineFilename(item,suggest);",context);
 assert.equal(cancelled,12);const result=await vm.runInContext('waitDownload(pendingDownload)',context);assert.equal(result.eimSkipped,name);
});
test('GHTK undefined export stops immediately instead of waiting or accepting a receipt',async()=>{
 const vm=require('node:vm');
 const code=fs.readFileSync('chrome-extension/docsync-sources/runner.js','utf8').split('(async()=>{')[0];
 const context=vm.createContext({document:{querySelector:()=>({})},location:{hash:'#run'},URL,Date,setTimeout,
  chrome:{storage:{session:{get:async()=>({})}},tabs:{query:async()=>[{id:1,url:'https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat'},{id:2,url:'https://cache.giaohangtietkiem.vn/undefined'}]},downloads:{onDeterminingFilename:{addListener(){}}}}});
 vm.runInContext(code,context);
 await assert.rejects(()=>vm.runInContext('waitDownload({id:null,tabs:new Set([1])})',context),/source_file/);
});
test('chat uses report-content year/date, skips unrelated attachments and validates shop',async()=>{
 const w=page(`<div class="messageList"><div id="content__1577098138597433344"><a href="https://cache.giaohangtietkiem.vn/d/abc123.xlsx">GHTK_bao_cao_van_hanh_va_dong_tien_30_11_S12734516.xlsx</a><p>GHTK gửi bạn Báo cáo vận hành và dòng tiền ngày 30/11/2026.</p></div><div id="content__1577098138597433345"><a href="https://cache.giaohangtietkiem.vn/d/aaa123.xlsx">danh_sach_don_hang_can_thanh_toan.xlsx</a></div></div>`,args.url);
 const rows=await w.sourcePage('pickupScan',args);assert.equal(rows.length,1);assert.equal(rows[0].day,'2026-11-30');assert.equal(rows[0].key,'P:1577098138597433344');
 await assert.rejects(()=>w.sourcePage('pickupScan',{...args,shop:'S999'}),/account/);w.close();
});
test('payment export selects exact session and exact export button',async()=>{
 const url='https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat';
 const w=page(`<table><tbody><tr><td>BC2200353909.S12734516.021226</td><td><button>Chi tiết</button><button id="export">Xuất excel</button><button>Chats</button></td></tr><tr><td>BC2200353910.S12734516.021226</td><td><button>Xuất excel</button></td></tr></tbody></table><ul><li title="Trang Kế" aria-disabled="true"></li></ul>`,url);
 let clicked=0;w.document.querySelector('#export').onclick=()=>clicked++;const p=await w.sourcePage('paymentPage',{...args,url});assert.equal(p.rows.length,2);assert.equal(p.rows[0].day,p.rows[1].day);assert.equal(p.next,false);
 await w.sourcePage('paymentExport',{...args,url,key:p.rows[0].key});assert.equal(clicked,1);await assert.rejects(()=>w.sourcePage('paymentExport',{...args,url,key:'missing'}),/coverage/);w.close();
});
test('Shopee refuses a different logged-in account before any action',async()=>{
 const w=page('<div class="subaccount-info"><span class="subaccount-name">another.shop</span></div>','https://banhang.shopee.vn/portal/sale/order');
 await assert.rejects(()=>w.sourcePage('shopeeExport',{...args,shop:'theanorganics'}),/account/);w.close();
});
test('Shopee verifies current-month range before requesting export',async()=>{
 const w=page(`<div class="subaccount-info"><span class="subaccount-name">theanorganics</span></div><button class="export-with-modal">Xuất</button><div class="eds-modal__content">Xuất Tất cả Đơn hàng<div class="eds-date-picker__input"><span class="eds-selector__inner">2026/11/03 – 2026/12/03</span></div><button id="export">Xuất</button></div><div class="eds-date-picker-panel__date"><span class="eds-picker-header__label">Tháng 12</span><span class="eds-picker-header__label">2026</span><span class="eds-date-table__cell-inner normal" id="first">1</span><span class="eds-date-table__cell-inner normal" id="last">3</span></div>`,'https://banhang.shopee.vn/portal/sale/order');
 let clicked=0;w.document.querySelector('#export').onclick=()=>clicked++;
 w.document.querySelector('#last').onclick=()=>w.document.querySelector('.eds-date-picker__input').textContent='2026/12/01 – 2026/12/03';
 await w.sourcePage('shopeeExport',{...args,shop:'theanorganics'});assert.equal(clicked,1);w.close();
});
test('Shopee downloads only a newly created matching report, not an older same-name report',async()=>{
 const name='Order.all.20261201_20261203.xlsx', stamp='2026-12-03 12:00:00';
 const w=page(`<div class="subaccount-info"><span class="subaccount-name">theanorganics</span></div><div class="eds-table eds-table__main-body"><table class="eds-table__body"><tbody><tr><td>tất cả</td><td>${stamp}</td><td>theanorganics</td><td>${name}</td></tr></tbody></table></div><table class="eds-table__body"><tbody><tr><td><button id="download">Tải về</button></td></tr></tbody></table>`,'https://banhang.shopee.vn/portal/settings/shop/reports/order');
 let clicked=0;w.document.querySelector('#download').onclick=()=>clicked++;
 const p={...args,shop:'theanorganics',name,baseline:[{stamp,shop:'theanorganics',name}]};assert.equal(await w.sourcePage('shopeeDownload',p),false);assert.equal(clicked,0);
 assert.equal(await w.sourcePage('shopeeDownload',{...p,baseline:[]}),true);assert.equal(clicked,1);w.close();
});

test('download attribution quarantines unknown exports instead of leaking them to DocSync intake',()=>{
 const vm=require('node:vm');const code=fs.readFileSync('chrome-extension/docsync-sources/runner.js','utf8').split('(async()=>{')[0];
 const events={addListener(){},removeListener(){}};
 const context=vm.createContext({document:{querySelector:()=>({})},location:{hash:'#'+'a'.repeat(32)},chrome:{downloads:{onDeterminingFilename:events}},URL,Date,setTimeout,clearInterval});
 vm.runInContext(code,context);
 const source='https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat';
 vm.runInContext(`pendingDownload={started:0,referrer:${JSON.stringify(source)},pattern:/^bien_ban_doi_soat_S12734516_TA_1793555058_897\\.xlsx$/,id:null};`,context);
 const received=[];context.suggest=value=>received.push(value);context.item={id:9,startTime:new Date().toISOString(),filename:'bien_ban_doi_soat_S12734516_TA_1793555058_897.xlsx',referrer:'https://other.example/'};
 vm.runInContext('determineFilename(item,suggest)',context);
 assert.match(received[0].filename,/DocSync-Staging\/unmatched\//);
 assert.equal(vm.runInContext('pendingDownload.id',context),null);
 context.item.referrer=new URL(source).origin+'/';vm.runInContext('pendingDownload.unexpected=false;determineFilename(item,suggest)',context);
 assert.equal(vm.runInContext('pendingDownload.id',context),9);
 assert.match(received[1].filename,/DocSync-Staging\/a{32}\//);
});

test('pickup suggests the run folder only for its own scheduled attachment',()=>{
 const vm=require('node:vm');
 const code=fs.readFileSync('chrome-extension/docsync-sources/runner.js','utf8').split('(async()=>{')[0];
 const context=vm.createContext({document:{querySelector:()=>({})},location:{hash:'#run'},
  chrome:{runtime:{id:'docsync'},downloads:{onDeterminingFilename:{addListener(){}}}}});
 vm.runInContext(code,context);
 const filename='DocSync-Staging/run/report.xlsx',url='https://cache.giaohangtietkiem.vn/d/abc.xlsx';
 Object.assign(context,{filename,url});
 vm.runInContext('pendingDownload={started:0,attachmentUrl:url,filename}',context);
 for(const [owner,attachment,expected] of [['docsync',url,filename],['other',url,undefined],['docsync',url+'2',undefined]]){
  context.item={startTime:new Date().toISOString(),url:attachment,byExtensionId:owner,filename:'report.xlsx'};
  context.suggest=result=>assert.equal(result?.filename,expected);
  vm.runInContext('determineFilename(item,suggest)',context);
 }
});

function shopeeReportPage(mainButtons,fixedButtons){
 const name='Order.all.20261201_20261207.xlsx';
 const w=page(`<div class="subaccount-info"><span class="subaccount-name">theanorganics</span></div><div class="eds-table"><div class="eds-table__main-body"><table class="eds-table__body"><tbody><tr><td>all</td><td>new</td><td>theanorganics</td><td>${name}</td><td>${mainButtons[0]}</td></tr><tr><td>all</td><td>old</td><td>theanorganics</td><td>older.xlsx</td><td>${mainButtons[1]}</td></tr></tbody></table></div><div class="eds-table__fixed-right"><table class="eds-table__body"><tbody><tr><td>${fixedButtons[0]}</td></tr><tr><td>${fixedButtons[1]}</td></tr></tbody></table></div></div>`,'https://banhang.shopee.vn/portal/settings/shop/reports/order');
 return {w,p:{...args,shop:'theanorganics',name,baseline:[]}};
}
test('Shopee waits while the matching report is generating despite older downloadable rows',async()=>{
 const {w,p}=shopeeReportPage(['Đang xử lý','<button>Tải về</button>'],['Đang xử lý','<button>Tải về</button>']);
 let clicked=0;w.document.querySelectorAll('button').forEach(b=>b.onclick=()=>clicked++);
 assert.equal(await w.sourcePage('shopeeDownload',p),false);assert.equal(clicked,0);w.close();
});
test('Shopee selects the matching fixed-right control when main-body buttons are duplicated',async()=>{
 const {w,p}=shopeeReportPage(['<button>Tải về</button>','<button>Tải về</button>'],['<button id="target">Tải về</button>','<button>Tải về</button>']);
 const clicked=[];w.document.querySelectorAll('button').forEach(b=>b.onclick=()=>clicked.push(b.id));
 assert.equal(await w.sourcePage('shopeeDownload',p),true);assert.deepEqual(clicked,['target']);w.close();
});
test('Shopee waits for a disabled report download and refuses ambiguous operation controls',async()=>{
 const {w,p}=shopeeReportPage(['',''],['<button disabled>Tải về</button>','<button>Tải về</button>']);
 assert.equal(await w.sourcePage('shopeeDownload',p),false);
 const cell=w.document.querySelector('.eds-table__fixed-right td');cell.innerHTML='<button>Tải về</button><button>Tải về</button>';
 await assert.rejects(()=>w.sourcePage('shopeeDownload',p),/coverage:shopee-download-ambiguous/);w.close();
});
