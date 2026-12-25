'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {validateSentinelReport,MAX_REPORT}=require('../sentinel_report.cjs');
const {createSentinelPanel}=require('../sentinel_panel.js');
const raw=fs.readFileSync(path.join(__dirname,'../fixtures/sentinel-l4-report.json')),base=JSON.parse(raw);
test('real recorded L4 report, bounded data-only parsing, contradictory certificates and duplicate keys refused',()=>{
 const r=validateSentinelReport(raw);assert.equal(r.profile,'dur3-sentinel-typed-l4-report-v1');
 assert.equal(r.hash,'25dbfc4dd79c73d5f62000d234e2c41db9ee76d1d20cd4e2c48465716dea168b');
 assert.deepEqual(r.levels.map(x=>x.status),['VERIFIED','UNSUPPORTED','UNSUPPORTED','VERIFIED','UNSUPPORTED','VERIFIED']);
 for(const b of [Buffer.from('x'.repeat(MAX_REPORT+1)),Buffer.from(raw.toString().replace('"certified": false','"certified": true')),
   Buffer.from(raw.toString().replace('"certified": false','"certified": false, "certified": false')),
   Buffer.from(raw.toString().replace('"functions": 2','"functions": 2, "\\u0066unctions": 2')),
   Buffer.from(raw.toString().replace('"certificate": null','"certificate": {}')),
   Buffer.from(raw.toString().replace('"compiler_sha256": "',' "compiler_sha256": "wrong')),
   Buffer.from(raw.toString().replace('"L2": {"scope"','"L2": {"status":"VERIFIED", "scope"'))])assert.throws(()=>validateSentinelReport(b));
 const original={...base,profile:'dur3-sentinel-typed-report-v1',levels:{...base.levels,L4:{status:'UNSUPPORTED',scope:'Not requested'}}};delete original.after_input;
 assert.equal(validateSentinelReport(Buffer.from(JSON.stringify(original))).levels[3].status,'UNSUPPORTED');
 const unavailable={profile:base.profile,certified:false,certificate:null,levels:{L1:{status:'UNKNOWN',scope:'unknown'},L2:base.levels.L2,L3:base.levels.L3,L4:{status:'UNKNOWN',scope:'unknown'},L5:base.levels.L5},shield:{status:'UNKNOWN',scope:'unknown'}};
 assert.equal(validateSentinelReport(Buffer.from(JSON.stringify(unavailable))).function,'не указана');
});
test('renderer explicit native picker only; raw data stays plain text; stale close discarded',async()=>{
 const make=()=>({children:[],textContent:'',setAttribute(){},append(...x){this.children.push(...x);},replaceChildren(){this.children=[];},set innerHTML(x){throw Error('unsafe html');}});
 const [panel,toggle,pick,status,summary,raw]=Array.from({length:6},make);let calls=0,resolve;
 const controller=createSentinelPanel({api:{openSentinelReport(...args){assert.equal(args.length,0);calls++;return new Promise(r=>resolve=r);}},panel,toggle,pick,status,summary,raw,doc:{createElement:()=>make()}});
 controller.open();assert.equal(calls,0);let pending=pick.onclick();const report=validateSentinelReport(Buffer.from(JSON.stringify({...base,reason:'<script>literal</script>'})));
 resolve({ok:true,name:'<report>.json',report});await pending;
 assert.match(status.textContent,/НЕ проверены/);assert.match(raw.textContent,/<script>literal<\/script>/);
 assert.equal(summary.children[0].textContent,'<report>.json');
 pending=pick.onclick();controller.close();resolve({ok:true,name:'example.json',report});await pending;
 assert.equal(raw.textContent,'');assert.equal(summary.children.length,0);
});
