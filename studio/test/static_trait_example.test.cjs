'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const core=require('../core.cjs');
test('real shipped static trait example checks explicit scalar dispatch, runs42, lowers to two concrete methods and refuses auto dispatch',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
 const b=process.env.DUR_GENESIS_PATH,source=await fs.readFile(path.join(__dirname,'../fixtures/static-trait.dur'),'utf8');
 const checked=await core.executeTyped(b,'check',source);assert.equal(checked.ok,true,JSON.stringify(checked));assert.match(checked.stdout,/3 functions/);
 const result=await core.executeTyped(b,'run',source);assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.value.int,'42');
 const ir=await core.inspectTyped(b,'ir',source);assert.equal(ir.ok,true,JSON.stringify(ir));
 assert.match(ir.stdout,/fn __genesis_trait_Score_bool_calc/);assert.match(ir.stdout,/fn __genesis_trait_Score_i64_calc/);assert.doesNotMatch(ir.stdout,/trait Score/);
 const bad=await core.executeTyped(b,'check',source.replace('Score::int::calc(','Score::auto::calc('));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');
});
