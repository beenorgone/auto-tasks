const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync('chrome-extension/docsync-sources/bridge.js','utf8');
function bridge(send){
 const replies=[],state={fetches:0};
 const location={hostname:'127.0.0.1',port:'8787',pathname:'/sources',origin:'http://127.0.0.1:8787'};
 const window={addEventListener:(name,fn)=>{state.pageMessage=fn;},postMessage:message=>replies.push(message)};
 const context=vm.createContext({location,window,Promise,chrome:{runtime:{id:'test',sendMessage:send,onMessage:{addListener:fn=>{state.extensionMessage=fn;}}}},
  document:{querySelector:()=>({content:'test'})},fetch:async()=>{state.fetches++;return {ok:true,json:async()=>({ok:true})};}});
 vm.runInContext(code,context);
 return {state,replies,send:message=>state.pageMessage({source:window,origin:location.origin,data:{channel:'docsync-sources',id:'1',...message}})};
}
test('synchronous invalidated-context errors return an actionable reply and do not escape',async()=>{
 const b=bridge(()=>{throw new Error('Extension context invalidated.');});
 assert.doesNotThrow(()=>b.send({method:'ping'}));await new Promise(setImmediate);
 assert.match(b.replies[0].error,/Tải lại trang DocSync/);
});
test('failed start cannot leave the bridge authorizing the rejected run',async()=>{
 const b=bridge(async()=>{throw new Error('Receiving end does not exist');});
 b.send({method:'start',job:{id:'failed-run'}});await new Promise(setImmediate);
 assert.match(b.replies[0].error,/mất kết nối/);
 assert.equal(b.state.extensionMessage({channel:'docsync-source-api',run_id:'failed-run',payload:{action:'receipt'}},{id:'test'},()=>{}),undefined);
 assert.equal(b.state.fetches,0);
});
test('a valid profile reply still reaches the page',async()=>{
 const b=bridge(async()=>({result:{id:'profile',version:'0.2.5'}}));
 b.send({method:'ping'});await new Promise(setImmediate);assert.equal(b.replies[0].result.id,'profile');
});
