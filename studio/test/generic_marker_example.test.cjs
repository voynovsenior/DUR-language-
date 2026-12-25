'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const core=require('../core.cjs');
test('real shipped empty marker example checks direct scalar obligations, runs42, erases marker declarations and refuses missing implementation',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
 const b=process.env.DUR_GENESIS_PATH,source=await fs.readFile(path.join(__dirname,'../fixtures/generic-marker.dur'),'utf8');
 const checked=await core.executeTyped(b,'check',source);assert.equal(checked.ok,true,JSON.stringify(checked));assert.match(checked.stdout,/2 functions/);
 const result=await core.executeTyped(b,'run',source);assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.value.int,'42');
 const ir=await core.inspectTyped(b,'ir',source);assert.equal(ir.ok,true,JSON.stringify(ir));
 assert.match(ir.stdout,/fn first \d+ \d+ i64 x:i64 y:bool/);assert.doesNotMatch(ir.stdout,/trait Numeric|impl Numeric/);
 const bad=await core.executeTyped(b,'check',source.replace('impl Numeric for int {}','impl Numeric for bool {}'));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');
});
