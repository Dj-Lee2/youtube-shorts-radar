// Offline migration regression: production app function, fake transport/storage only.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, '../server/static/app.js'), 'utf8');
const migration = source.slice(source.indexOf('async function useServer() {'), source.indexOf("function useLocal(err = '')"));
async function run({count=501, skippedAt=-1, failAt=-1, retry=false}={}) {
  const original = Array.from({length:count}, (_,i)=>({id:String(i).padStart(11,'0'),t:1700000000000+i,note:'한'.repeat(2000)}));
  let local = structuredClone(original), backup, calls=0, maxBytes=0;
  const server = new Map([['00000000000',{...original[0],note:'existing server note'}]]);
  const ctx = {
    SV:{err:''}, loadServerSaved:async()=>{},
    store:{get:()=>local,set:(_k,v)=>{local=v;}},
    localStorage:{setItem:(_k,v)=>{backup=JSON.parse(v);}},
    savedApi:async(method,path,body)=>{
      assert.equal(method,'POST');assert.equal(path,'/import');
      const bytes=Buffer.byteLength(JSON.stringify(body)); maxBytes=Math.max(maxBytes,bytes);
      assert.ok(bytes<=64*1024, `body ${bytes} must fit server`);
      assert.ok(body.items.length<=500);
      const nth=calls++;
      if(nth===failAt)throw Error('offline transport failure');
      if(nth===skippedAt)return {added:0,skipped:body.items.length};
      let added=0;for(const x of body.items){if(!server.has(x.id)){server.set(x.id,x);added++;}}
      return {added,skipped:0};
    },
  };
  vm.createContext(ctx);vm.runInContext(migration,ctx);
  if(failAt>=0)await assert.rejects(ctx.useServer(),/offline transport failure/);else await ctx.useServer();
  if(skippedAt>=0||failAt>=0){
    assert.deepEqual(local,original,'all local originals survive interrupted/partial import');
    assert.equal(backup,undefined);
    if(skippedAt>=0)assert.match(ctx.SV.err,/원본은 유지/);
  }else{
    assert.equal(local.length,0);assert.deepEqual(backup,original);assert.equal(server.size,count);
  }
  if(retry){skippedAt=-1;failAt=-1;await ctx.useServer();assert.equal(server.size,count);assert.equal(local.length,0);assert.deepEqual(backup,original);}
  assert.equal(server.get('00000000000').note,'existing server note','existing server note not overwritten');
  return {calls,maxBytes};
}
(async()=>{
  for(const [name,opts] of [
    ['501 long Korean notes fully imported',{}],
    ['capacity skips retain every original, then retry',{skippedAt:2,retry:true}],
    ['network failure retains every original, then retry',{failAt:2,retry:true}],
  ]) console.log('PASS',name,JSON.stringify(await run(opts)));
})().catch(e=>{console.error(e);process.exitCode=1;});
