'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const core=require('../core.cjs');
test('real shipped two-method trait example checks explicit scalar cross-method dispatch, runs42, lowers to four concrete methods and refuses method cycles',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
 const b=process.env.DUR_GENESIS_PATH,source=await fs.readFile(path.join(__dirname,'../fixtures/two-static-methods.dur'),'utf8');
 const checked=await core.executeTyped(b,'check',source);assert.equal(checked.ok,true,JSON.stringify(checked));assert.match(checked.stdout,/5 functions/);
 const result=await core.executeTyped(b,'run',source);assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.value.int,'42');
 const ir=await core.inspectTyped(b,'ir',source);assert.equal(ir.ok,true,JSON.stringify(ir));
 for(const n of ['bool_pick','bool_score','i64_pick','i64_score'])assert.match(ir.stdout,new RegExp('fn __genesis_trait_Duo_'+n));
 const bad=await core.executeTyped(b,'check',source.replace('return a;','return Duo::int::score(a,b);'));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');
});
