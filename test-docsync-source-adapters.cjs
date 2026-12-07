const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require('jsdom');
const adapter=fs.readFileSync('chrome-extension/docsync-sources/adapters.js','utf8');
function page(html,url){const dom=new JSDOM(html,{url,runScripts:'outside-only'});dom.window.HTMLElement.prototype.getBoundingClientRect=function(){return {width:100,height:30};};dom.window.setTimeout=fn=>setTimeout(fn,0);dom.window.eval(adapter+'\nwindow.sourcePage=sourcePage;');return dom.window;}
const args={shop:'S12734516',first_day:'2026-11-30',today:'2026-12-03',url:'https://khachhang.giaohangtietkiem.vn/web/chat-order/t/8907446466677520402_31'};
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
