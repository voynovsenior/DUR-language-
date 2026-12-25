'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const core=require('../core.cjs');
test('real shipped example checks and explicitly runs to 42 with four independent scalar specializations',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
 const b=process.env.DUR_GENESIS_PATH,source=await fs.readFile(path.join(__dirname,'../fixtures/generic-two.dur'),'utf8');
 const checked=await core.executeTyped(b,'check',source);assert.equal(checked.ok,true,JSON.stringify(checked));assert.match(checked.stdout,/5 functions/);
 const result=await core.executeTyped(b,'run',source);assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.value.int,'42');
 const ir=await core.inspectTyped(b,'ir',source);assert.equal(ir.ok,true,JSON.stringify(ir));
 for(const n of ['bool_bool','bool_i64','i64_bool','i64_i64'])assert.match(ir.stdout,new RegExp('fn first__genesis_'+n));
 const bad=await core.executeTyped(b,'check',source.replace('first::<bool,bool>','first::<bool>'));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');
});
