'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),{execFileSync}=require('node:child_process');
const core=require('../core.cjs');
test('real local Option/Result example runs42, scalarizes both sums and rejects missing match arm',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
 const b=process.env.DUR_GENESIS_PATH,file=path.join(__dirname,'../fixtures/option-result.dur'),source=await fs.readFile(file,'utf8');
 const checked=await core.executeTyped(b,'check',source);assert.equal(checked.ok,true,JSON.stringify(checked));assert.match(checked.stdout,/7 functions/);
 const result=await core.executeTyped(b,'run',source);assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.value.int,'42');
 const ir=await core.inspectTyped(b,'ir',source);assert.equal(ir.ok,true);for(const n of ['option_value','result_value','genesis_join_0_0','genesis_join_0_1','genesis_join_1_0','genesis_join_1_1'])assert.match(ir.stdout,new RegExp('fn '+n+' '));assert.doesNotMatch(ir.stdout,/Option<int>|Result<int,int>/);
 const branch=(fn,flag,n)=>JSON.parse(execFileSync(b,['typed','run',file,'--function',fn,'--arg',flag,'--arg',n],{encoding:'utf8'})).value.int;
 assert.equal(branch('option_value','true','19'),'20');assert.equal(branch('option_value','false','19'),'0');assert.equal(branch('result_value','true','21'),'21');assert.equal(branch('result_value','false','21'),'22');
 const bad=await core.executeTyped(b,'check',source.replace('Option::None => { return 0; }',''));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');
 const t=await fs.mkdtemp(path.join(os.tmpdir(),'studio-standard-sum-'));try{for(const [target,ext,compiler,args] of [['c','c',process.env.DUR_CC_PATH,['-std=c11','-O2']],['rust','rs',process.env.DUR_RUSTC_PATH,['--edition=2021','-O']]]){const out=await core.morphPreview(b,'typed:'+target,source);assert.equal(out.ok,true,JSON.stringify(out));if(compiler){const input=path.join(t,'preview.'+ext),output=path.join(t,'program-'+target+(process.platform==='win32'?'.exe':''));await fs.writeFile(input,out.stdout);execFileSync(compiler,[...args,input,'-o',output],{encoding:'utf8',timeout:120000});assert.equal(execFileSync(output,[],{encoding:'utf8'}),'42\n');}}}finally{await fs.rm(t,{recursive:true,force:true});}
});
