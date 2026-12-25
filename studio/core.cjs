'use strict';
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { execFile } = require('node:child_process');
const LIMIT = 65536;
const SAMPLE = '// Первый проект на DUR\nint main() {\n    int answer = 6 * 7;\n    return answer;\n}\n';

function validateText(text) {
  if (typeof text !== 'string' || Buffer.byteLength(text, 'utf8') > LIMIT)
    throw Error('Размер файла превышает 64 КиБ.');
}
async function load(file) {
  const stat = await fs.lstat(file);
  if (!stat.isFile() || stat.size > LIMIT) throw Error('Нужен обычный текстовый файл до 64 КиБ.');
  const handle = await fs.open(file, 'r');
  try {
    const buffer = Buffer.alloc(LIMIT + 1);
    const { bytesRead } = await handle.read(buffer, 0, buffer.length, 0);
    if (bytesRead > LIMIT) throw Error('Размер файла превышает 64 КиБ.');
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer.subarray(0, bytesRead));
  } finally { await handle.close(); }
}

function call(binary, args, dir) {
  return new Promise((resolve) => execFile(binary, args, {
    cwd: dir, timeout: 10000, maxBuffer: 128 * 1024, windowsHide: true,
    encoding: 'utf8', shell: false
  }, (error, stdout, stderr) => resolve({
    ok: !error, stdout, stderr: stderr || (error ? error.message : '')
  })));
}
async function execute(binary, mode, text) {
  validateText(text);
  if (!['run', 'check'].includes(mode)) throw Error('Неизвестная команда.');
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'dur-studio-'));
  const started = Date.now();
  try {
    const source = path.join(dir, 'buffer.dur'), code = path.join(dir, 'buffer.durb');
    await fs.writeFile(source, text, { flag: 'wx' });
    let r = mode === 'check' ? await call(binary, ['check', source], dir) :
      await call(binary, ['build', source, code], dir);
    if (mode === 'run' && r.ok) r = await call(binary, ['run', code], dir);
    return { ...r, elapsed: Date.now() - started };
  } finally { await fs.rm(dir, { recursive: true, force: true }); }
}
// A separate bounded Genesis conversion path; target and source are the only
// renderer inputs. Never execute generated output or renderer-chosen files.
const MORPH_TARGETS = new Map([
  ['c',{typed:false,lang:'c'}],['rust',{typed:false,lang:'rust'}],
  ['python',{typed:false,lang:'python'}],['go',{typed:false,lang:'go'}],
  ['typed:c',{typed:true,lang:'c'}],['typed:rust',{typed:true,lang:'rust'}],
  ['typed:python',{typed:true,lang:'python'}],['typed:go',{typed:true,lang:'go'}],
  ['typed:javascript',{typed:true,lang:'javascript'}],['typed:cpp',{typed:true,lang:'cpp'}],['typed:typescript',{typed:true,lang:'typescript'}],['typed:java',{typed:true,lang:'java'}],['typed:wat',{typed:true,lang:'wat'}],['typed:zig',{typed:true,lang:'zig'}],['typed:kotlin',{typed:true,lang:'kotlin'}],['typed:csharp',{typed:true,lang:'csharp'}],['typed:swift',{typed:true,lang:'swift'}],
]);
async function morphPreview(binary, target, text) {
  validateText(text);
  // Renderer keys are exact, closed choices; never split unchecked strings,
  // infer a profile from source, or retry a refusal via another profile.
  const selected = MORPH_TARGETS.get(target);
  if (!selected) throw Error('Неизвестный язык Morph.');
  if (typeof binary !== 'string' || !binary) throw Error('DUR Genesis недоступен.');
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'dur-morph-'));
  const started = Date.now();
  try {
    const source = path.join(dir, 'buffer.dur');
    await fs.writeFile(source, text, { flag: 'wx', mode: 0o600 });
    const args = selected.typed
      ? ['typed', 'convert', source, '--to', selected.lang]
      : ['convert', source, '--to', selected.lang];
    const result = await call(path.resolve(binary), args, dir);
    // Do not display a partial conversion if a child exceeded the timeout or
    // output limit. Fail closed and allow the next preview to try again.
    return { ok: result.ok, stdout: result.ok ? result.stdout : '',
      stderr: result.stderr.slice(0, 4096), elapsed: Date.now() - started };
  } finally { await fs.rm(dir, { recursive: true, force: true }); }
}
// Import is a separate read-only typed action. Input snapshots originate in
// a native chooser controlled by main; never execute selected source files.
const IMPORT_LANGUAGES = new Map([['c','c'],['rust','rs'],['python','py'],['go','go']]);
const IMPORT_TARGET_LIMIT = 2 * 1024 * 1024;
const IMPORT_IR_LIMIT = 262144;
function importChoice(mode,language) {
  // JavaScript has only restricted annotated source import. Its exported ESM
  // is deliberately not accepted as that source profile or metadata import.
  if(mode==='source'&&language==='javascript')
    return {mode,language,extension:'mjs',extensions:['js','mjs'],sourceLimit:LIMIT};
  if(mode==='source'&&language==='java')
    return {mode,language,extension:'java',sourceLimit:LIMIT};
  if(mode==='source'&&language==='typescript')
    return {mode,language,extension:'mts',extensions:['ts','mts'],sourceLimit:LIMIT};
  if(mode==='source'&&language==='kotlin')
    return {mode,language,extension:'kt',sourceLimit:LIMIT};
  if(mode==='source'&&language==='csharp')
    return {mode,language,extension:'cs',sourceLimit:LIMIT};
  if(mode==='source'&&language==='swift')
    return {mode,language,extension:'swift',sourceLimit:LIMIT};
  if(mode==='source'&&language==='zig')
    return {mode,language,extension:'zig',sourceLimit:LIMIT};
  if(mode==='source'&&language==='cpp')
    return {mode,language,extension:'cpp',sourceLimit:LIMIT};
  if(mode==='source'&&language==='wat')
    return {mode,language,extension:'wat',sourceLimit:LIMIT};

  if (!['source','metadata'].includes(mode)||!IMPORT_LANGUAGES.has(language))
    throw Error('Неизвестный режим или язык импорта.');
  return {mode,language,extension:IMPORT_LANGUAGES.get(language),
    sourceLimit:mode==='metadata'?IMPORT_TARGET_LIMIT:LIMIT};
}
function validImportBytes(bytes,limit) {
  if (!Buffer.isBuffer(bytes)||bytes.length===0||bytes.length>limit)
    throw Error('Файл импорта пуст или превышает ограничение размера.');
  // Check UTF-8 without changing any bytes; exact metadata verification
  // must see the original target bytes including line endings or BOM.
  new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);
  if (bytes.includes(0)) throw Error('Нужен текстовый файл.');
}
async function readImportSnapshot(filename, extension, limit) {
  if (typeof filename!=='string'||!path.isAbsolute(filename)||
      path.extname(filename).toLowerCase()!=='.'+extension||
      ![LIMIT,IMPORT_TARGET_LIMIT,IMPORT_IR_LIMIT].includes(limit))
    throw Error('Неподходящий файл импорта.');
  const before=await fs.lstat(filename,{bigint:true});
  if (!before.isFile()||before.size<1n||before.size>BigInt(limit))
    throw Error('Нужен обычный текстовый файл допустимого размера.');
  const canonical=await fs.realpath(filename);
  const c=require('node:fs').constants;
  const handle=await fs.open(canonical,c.O_RDONLY|(c.O_NOFOLLOW||0)|(c.O_NONBLOCK||0));
  try {
    const stat=await handle.stat({bigint:true});
    if(!stat.isFile()||stat.dev!==before.dev||stat.ino!==before.ino||stat.size!==before.size)
      throw Error('Выбранный файл изменился.');
    const buffer=Buffer.alloc(Number(before.size)+1);
    let offset=0;
    while(offset<buffer.length){
      const {bytesRead}=await handle.read(buffer,offset,buffer.length-offset,offset);
      if(!bytesRead)break;offset+=bytesRead;
    }
    const after=await handle.stat({bigint:true});
    const named=await fs.lstat(filename,{bigint:true});
    if(offset!==Number(before.size)||after.size!==stat.size||after.mtimeNs!==stat.mtimeNs||
       after.ctimeNs!==stat.ctimeNs||!named.isFile()||named.dev!==stat.dev||named.ino!==stat.ino||
       named.size!==stat.size||named.mtimeNs!==stat.mtimeNs||named.ctimeNs!==stat.ctimeNs)
      throw Error('Выбранный файл изменился.');
    const data=buffer.subarray(0,offset);
    validImportBytes(data,limit);
    return data;
  } finally {await handle.close();}
}
function importRefusal(message) {
  const err=typeof message==='string'?message:'';
  if(err.includes('target differs at byte'))return 'Экспорт не совпадает с IR8. Выбери неизменённый экспорт и соответствующий .durir.';
  if(err.includes('invalid canonical IR8 sidecar'))return 'Некорректный канонический IR8 .durir.';
  return 'Исходник не поддерживается выбранным ограниченным Typed Morph. Другой режим автоматически не используется.';
}
async function importTyped(binary,mode,language,source,ir=null,sourceName=null) {
  const choice=importChoice(mode,language);
  // Java public class identity is part of the actual compiler contract.
  // Preserve the native-selected basename exactly, never infer it from input.
  if(language==='java'){
    if(typeof sourceName!=='string'||!/^[A-Za-z_][A-Za-z0-9_]{0,127}\.java$/.test(sourceName))throw Error('Нужно точное имя Java-файла.');
  }else if(sourceName!==null)throw Error('Недопустимое имя файла импорта.');
  validImportBytes(source,choice.sourceLimit);
  if(mode==='metadata')validImportBytes(ir,IMPORT_IR_LIMIT);
  else if(ir!==null)throw Error('Для импорта без метаданных IR8 не требуется.');
  const started=Date.now();
  const fail=(stderr)=>({ok:false,status:'error',mode,language,stdout:'',stderr,elapsed:Date.now()-started});
  if(typeof binary!=='string'||!binary)return fail('DUR Genesis недоступен.');
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'dur-typed-import-'));
  try {
    const target=path.join(dir,language==='java'?sourceName:'source.'+choice.extension),sidecar=path.join(dir,'source.durir');
    await fs.writeFile(target,source,{flag:'wx',mode:0o600});
    if(mode==='metadata')await fs.writeFile(sidecar,ir,{flag:'wx',mode:0o600});
    const args=mode==='metadata'
      ?['typed','import',target,'--from',language,'--ir',sidecar]
      :['typed','import-source',target,'--from',language];
    return await new Promise(resolve=>execFile(path.resolve(binary),args,{
      cwd:dir,timeout:10000,maxBuffer:128*1024,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>{
      if(error&&(error.code!==1||error.killed||error.signal))
        return resolve(fail('Импорт прерван или недоступен.'));
      try {
        const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
        const err=decoder.decode(stderr);
        if(error)return resolve(fail(importRefusal(err)));
        if(err!=='')return resolve(fail('Некорректный ответ импорта.'));
        validImportBytes(stdout,LIMIT);
        const text=decoder.decode(stdout);
        if(!text.trim())return resolve(fail('Пустой результат импорта.'));
        return resolve({ok:true,status:'imported',mode,language,stdout:text,stderr:'',elapsed:Date.now()-started});
      }catch{return resolve(fail('Некорректный или слишком большой результат импорта.'));}
    }));
  } finally {await fs.rm(dir,{recursive:true,force:true});}
}

// Read-only inspection uses the compiler's existing typed CLI. A returned
// string is IR text, not machine code, execution, or a proof certificate.
const INSPECT_MODES=new Map([
  ['ir',null],['arm64-macos','arm64-apple-macosx11.0.0'],
  ['arm64-linux','aarch64-unknown-linux-gnu'],['x86_64-linux','x86_64-unknown-linux-gnu']
]);
function validateInspectionOutput(mode,output) {
  if(!INSPECT_MODES.has(mode)||typeof output!=='string')throw Error('Неизвестный вид IR8/LLVM.');
  const limit=mode==='ir'?262144:2*1024*1024;
  const header=mode==='ir'?'DURIR 8 i64-bool-checked\n':
    '; DUR Genesis Turbo IR8 typed v1\nsource_filename = "genesis_typed"\ntarget triple = "'+INSPECT_MODES.get(mode)+'"\n';
  if(Buffer.byteLength(output,'utf8')>limit||!output.startsWith(header)||!output.endsWith('\n')||
     /[^\x09\x0a\x20-\x7e]/.test(output))throw Error('Некорректный результат или архитектура IR8/LLVM.');
}
// Source spans in IR8 are UTF-8 byte offsets, whereas textarea selection
// uses UTF-16 indices. This is navigation metadata from actual trusted
// compiler output, NOT a source map, proof, or independent IR validator.
function inspectionSourceSpans(wire,source) {
  validateInspectionOutput('ir',wire);
  validateText(source);
  const boundaries=new Map([[0,0]]);
  let bytes=0;
  for(let i=0;i<source.length;){
    const cp=source.codePointAt(i);
    // Refuse ambiguous replacement of a lone UTF-16 surrogate; the displayed
    // IR can still be inspected/saved without navigation.
    if(cp>=0xd800&&cp<=0xdfff)throw Error('Непарный UTF-16 символ.');
    i+=cp>0xffff?2:1;
    bytes+=cp<=0x7f?1:cp<=0x7ff?2:cp<=0xffff?3:4;
    boundaries.set(bytes,i);
  }
  if(bytes!==Buffer.byteLength(source,'utf8'))throw Error('Некорректные границы UTF-8.');
  const rows=wire.slice(0,-1).split('\n'),spans=[];
  const id=/^[A-Za-z_][A-Za-z0-9_]{0,127}$/;
  const number=/^(?:0|[1-9][0-9]{0,4})$/;
  let previous='',cursor=1;
  while(cursor<rows.length){
    const f=rows[cursor++].split(' ');
    if(f.length<5||f.length>21||f[0]!=='fn'||!id.test(f[1])||
       f[1]<=previous||!number.test(f[2])||!number.test(f[3])||
       !['i64','bool'].includes(f[4])||spans.length>=128)
      throw Error('Некорректная сигнатура IR8.');
    previous=f[1];
    const params=new Set();
    for(const entry of f.slice(5)){
      const pair=entry.split(':');
      if(pair.length!==2||!id.test(pair[0])||!['i64','bool'].includes(pair[1])||params.has(pair[0]))
        throw Error('Некорректная сигнатура IR8.');
      params.add(pair[0]);
    }
    const byteStart=Number(f[2]),byteEnd=Number(f[3]);
    if(byteStart>=byteEnd||!boundaries.has(byteStart)||!boundaries.has(byteEnd))
      throw Error('Диапазон IR8 не совпадает с границами исходного текста.');
    spans.push({name:f[1],byteStart,byteEnd,start:boundaries.get(byteStart),end:boundaries.get(byteEnd)});
    let count=0,last='';
    while(cursor<rows.length&&rows[cursor]!=='end'){
      const row=rows[cursor++];
      if(row.startsWith('fn ')||!row||++count>4096)throw Error('Некорректная структура IR8.');
      last=row;
    }
    if(cursor===rows.length||count<2||last!=='ret')throw Error('Некорректная структура IR8.');
    cursor++; // exact end row
  }
  if(!spans.some(span=>span.name==='main'))throw Error('Отсутствует main IR8.');
  return spans;
}
function inspectionExtension(mode) {
  if(!INSPECT_MODES.has(mode))throw Error('Неизвестный вид IR8/LLVM.');
  return mode==='ir'?'.durir':'.ll';
}
// Core receives only a trusted main-selected Save As filename and previously
// compiled immutable output. A temporary file in the same directory is
// flushed before an exclusive hardlink publishes it at the requested name.
// Existing files (including links) are never replaced. A filesystem unable
// to atomically create that link is refused, not handled by a weaker write.
// The final stillCurrent check is immediately before issuing publication;
// after this commit point a completed save remains saved.
async function saveInspectionOutput(filename,mode,output,stillCurrent) {
  validateInspectionOutput(mode,output);
  const extension=inspectionExtension(mode);
  if(typeof filename!=='string'||!path.isAbsolute(filename)||!filename||
     typeof stillCurrent!=='function')throw Error('Недопустимый путь сохранения.');
  if(!path.extname(filename))filename+=extension;
  if(path.extname(filename).toLowerCase()!==extension)
    return {ok:false,status:'error',message:'Выбери расширение '+extension+'.'};
  if(!stillCurrent())return {ok:false,status:'error',message:'Снимок устарел.'};
  let stagedDir,staged;
  try{
    const parent=await fs.realpath(path.dirname(filename));
    const identity=await fs.lstat(parent,{bigint:true});
    if(!identity.isDirectory())throw Error('Нужна обычная папка.');
    const destination=path.join(parent,path.basename(filename));
    stagedDir=await fs.mkdtemp(path.join(parent,'.dur-inspection-'));
    staged=path.join(stagedDir,'output');
    const handle=await fs.open(staged,'wx',0o600);
    try{await handle.writeFile(output,'utf8');await handle.sync();}finally{await handle.close();}
    const now=await fs.lstat(parent,{bigint:true});
    if(!now.isDirectory()||now.dev!==identity.dev||now.ino!==identity.ino)
      throw Error('Папка изменилась.');
    if(!stillCurrent())return {ok:false,status:'error',message:'Снимок устарел.'};
    await fs.link(staged,destination);
    return {ok:true,status:'saved',name:path.basename(destination).slice(0,128),message:''};
  }catch(e){
    return {ok:false,status:'error',message:e.code==='EEXIST'?'Файл уже существует. Выбери новое имя.':
      'Не удалось сохранить новый файл без перезаписи.'};
  }finally{
    // Do not recursively remove a user-controlled path. Only our private
    // staging file and empty staging directory are eligible for cleanup.
    if(staged)await fs.unlink(staged).catch(()=>{});
    if(stagedDir)await fs.rmdir(stagedDir).catch(()=>{});
  }
}
async function inspectTyped(binary,mode,text) {
  validateText(text);
  if(!INSPECT_MODES.has(mode))throw Error('Неизвестный вид IR8/LLVM.');
  const started=Date.now(),limit=mode==='ir'?262144:2*1024*1024;
  const fail=stderr=>({ok:false,mode,stdout:'',stderr,elapsed:Date.now()-started});
  if(typeof binary!=='string'||!binary)return fail('DUR Genesis недоступен.');
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'dur-inspect-'));
  try{
    const source=path.join(dir,'buffer.dur');
    await fs.writeFile(source,text,{flag:'wx',mode:0o600});
    const args=mode==='ir'?['typed','ir',source]:['typed','llvm',source,'--target',mode];
    return await new Promise(resolve=>execFile(path.resolve(binary),args,{
      cwd:dir,timeout:10000,maxBuffer:limit,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>{
      if(error)return resolve(fail('Генерация IR8/LLVM прервана, недоступна или исходник не поддерживается.'));
      if(stderr.length!==0||stdout.length===0||stdout.length>limit)return resolve(fail('Некорректный результат IR8/LLVM.'));
      let output;
      try{output=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(stdout);}catch{return resolve(fail('Некорректная кодировка IR8/LLVM.'));}
      try{validateInspectionOutput(mode,output);}catch{return resolve(fail('Некорректный результат или архитектура IR8/LLVM.'));}
      return resolve({ok:true,mode,stdout:output,stderr:'',elapsed:Date.now()-started});
    }));
  }finally{await fs.rm(dir,{recursive:true,force:true});}
}

const TEST_REPORT_LIMIT = 128 * 1024;
const TEST_COUNT_LIMIT = 32;
const TEST_FUEL = 65536;
const I64_MIN = -(2n ** 63n), I64_MAX = 2n ** 63n - 1n;

function exactFields(value, fields) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Object.keys(value).length === fields.length &&
    fields.every(key => Object.hasOwn(value, key));
}
function inRange(n, lo, hi) {
  return Number.isSafeInteger(n) && n >= lo && n <= hi;
}
function identifier(s) {
  return typeof s === 'string' && s.trim() === s && /^[A-Za-z_][A-Za-z0-9_]{0,127}$/.test(s);
}
function signedI64(s) {
  return typeof s === 'string' && s.trim() === s && s.length <= 20 && /^(?:0|-?[1-9][0-9]*)$/.test(s) &&
    BigInt(s) >= I64_MIN && BigInt(s) <= I64_MAX;
}
function projectName(s) {
  return typeof s === 'string' && s.trim() === s && /^[a-z][a-z0-9_-]{0,63}$/.test(s) &&
    !/^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(s);
}
function versionName(s) {
  return typeof s === 'string' && s.trim() === s && s.length <= 32 &&
    /^(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)$/.test(s) &&
    s.split('.').every(part => inRange(Number(part), 0, 0xffffffff));
}
function malformed() {
  throw Error('Некорректный отчёт тестов DUR Genesis.');
}

// CLI emits a compact canonical JSON object followed by LF. Requiring a
// round trip rejects duplicate members, trailing values, and noncanonical
// encodings; CRLF at the final line is tolerated on Windows.
function validateProjectTestReport(raw, profile = 'legacy') {
  const expected = profile==='legacy'?'genesis-project-test-v1':profile==='typed'?'genesis-typed-project-test-v1':null;
  if (!expected) malformed();
  if (typeof raw !== 'string' || Buffer.byteLength(raw, 'utf8') > TEST_REPORT_LIMIT)
    malformed();
  let r;
  try { r = JSON.parse(raw); } catch { malformed(); }
  if (raw !== JSON.stringify(r) + '\n' && raw !== JSON.stringify(r) + '\r\n') malformed();
  if (!exactFields(r, ['profile','project','version','status','total','passed','failed','max_tests',
    'fuel_per_test','fuel_used','tests']) ||
    r.profile !== expected || !projectName(r.project) || !versionName(r.version) ||
    !['passed','failed'].includes(r.status) || r.max_tests !== TEST_COUNT_LIMIT ||
    r.fuel_per_test !== TEST_FUEL || !inRange(r.total,1,TEST_COUNT_LIMIT) ||
    !inRange(r.passed,0,r.total) || !inRange(r.failed,0,r.total) ||
    !inRange(r.fuel_used,1,r.total * TEST_FUEL) || !Array.isArray(r.tests) ||
    r.tests.length !== r.total || r.passed+r.failed !== r.total)
    malformed();

  let previous = '', passed = 0, fuel = 0;
  for (const t of r.tests) {
    if (t === null || typeof t !== 'object' || !identifier(t.name) || !t.name.startsWith('test_') ||
      t.name <= previous || !inRange(t.fuel_used,1,TEST_FUEL) || !['passed','failed'].includes(t.status))
      malformed();
    previous = t.name;
    let ok;
    if (t.outcome === 'returned') {
      if (!exactFields(t,['name','status','outcome','value','fuel_used']) || !signedI64(t.value))
        malformed();
      ok = t.value === '0';
    } else if (t.outcome === 'trapped') {
      const trap = t.trap;
      if (!exactFields(t,['name','status','outcome','trap','fuel_used']) ||
        !exactFields(trap,['kind','function','pc','span']) ||
        !['overflow','division_by_zero','invalid_shift','fuel_exhausted'].includes(trap.kind) ||
        !identifier(trap.function) || !inRange(trap.pc,0,4095) ||
        !Array.isArray(trap.span) || trap.span.length !== 2 ||
        !inRange(trap.span[0],0,65535) || !inRange(trap.span[1],1,65536) ||
        trap.span[0] >= trap.span[1] ||
        (trap.kind === 'fuel_exhausted' && t.fuel_used !== TEST_FUEL))
        malformed();
      ok = false;
    } else malformed();
    if (t.status !== (ok ? 'passed':'failed')) malformed();
    if (ok) passed++;
    fuel += t.fuel_used;
  }
  if (passed !== r.passed || fuel !== r.fuel_used ||
    r.status !== (r.failed === 0 ? 'passed':'failed')) malformed();
  return r;
}

// Explicit IR8 editor path: fixed nullary main entry, fixed fuel, no trace.
// The admitted main returns int; Bool is usable inside typed functions but
// cannot be returned by main. Do not treat a successful CLI process as a
// successful VM return: a trapped result is also reported as JSON on exit 0.
const TYPED_FUEL = 65536;
const TYPED_RESULT_LIMIT = 16384;
function typedError(message, started) {
  return {ok:false,profile:'typed',outcome:'error',stdout:'',stderr:message,elapsed:Date.now()-started};
}
function classifyTypedResult(mode, exitCode, stdout, stderr, sourceBytes) {
  const started=Date.now();
  const fail=()=>typedError('DUR Genesis не вернул корректный результат IR8.',started);
  if (!['check','run'].includes(mode) || !inRange(sourceBytes,1,LIMIT) ||
      typeof stdout!=='string' || typeof stderr!=='string' ||
      Buffer.byteLength(stdout,'utf8')>TYPED_RESULT_LIMIT ||
      Buffer.byteLength(stderr,'utf8')>TYPED_RESULT_LIMIT)
    return fail();
  if (exitCode!==0) {
    // Refusals can include local paths or arbitrary compiler diagnostic text.
    // No raw child output reaches the renderer on invalid/stopped execution.
    return typedError('Исходный код не прошёл IR8 или запуск недоступен.',started);
  }
  if (stderr!=='') return fail();
  if (mode==='check') {
    const m=/^OK DURIR 8 i64-bool-checked \(([1-9][0-9]{0,2}) functions; no machine certification\)\r?\n$/.exec(stdout);
    if(!m || m[0]!==stdout || !inRange(Number(m[1]),1,128))return fail();
    return {ok:true,profile:'typed',outcome:'checked',stdout:stdout.trimEnd(),stderr:'',elapsed:0};
  }
  let r;
  try { r=JSON.parse(stdout); } catch { return fail(); }
  if (stdout!==JSON.stringify(r)+'\n' && stdout!==JSON.stringify(r)+'\r\n')return fail();
  if (!r || r.profile!=='genesis-typed-vm-v1' || !inRange(r.fuel_used,1,TYPED_FUEL) ||
      r.trace_truncated!==false || !Array.isArray(r.trace) || r.trace.length!==0)return fail();
  if (r.outcome==='returned') {
    if (!exactFields(r,['profile','outcome','value','fuel_used','trace_truncated','trace']) ||
        !exactFields(r.value,['int']) || !signedI64(r.value.int))return fail();
    return {ok:true,profile:'typed',outcome:'returned',value:{int:r.value.int},stdout:r.value.int+'\n',stderr:'',elapsed:0};
  }
  if (r.outcome==='trapped') {
    const t=r.trap;
    if (!exactFields(r,['profile','outcome','trap','fuel_used','trace_truncated','trace']) ||
        !exactFields(t,['kind','function','pc','span']) ||
        !['overflow','division_by_zero','invalid_shift','fuel_exhausted'].includes(t.kind) ||
        !identifier(t.function) || !inRange(t.pc,0,4095) ||
        !Array.isArray(t.span) || t.span.length!==2 ||
        !inRange(t.span[0],0,sourceBytes-1) || !inRange(t.span[1],1,sourceBytes) ||
        t.span[0]>=t.span[1] ||
        (t.kind==='fuel_exhausted' && r.fuel_used!==TYPED_FUEL))return fail();
    return {ok:false,profile:'typed',outcome:'trapped',trap:t,stdout:'',stderr:'IR8 VM: '+t.kind+' · '+t.function+' (pc '+t.pc+')',elapsed:0};
  }
  return fail();
}
// A recorded VM timeline is not a native reverse debugger or an
// instruction-level source map. Only actual compiler JSON is displayed.
const TRACE_LIMIT=512, TRACE_BYTES=4*1024*1024, TRACE_FUEL=65536;
function validateTypedTimeline(raw,sourceBytes){
  const fail=()=>{throw Error('Некорректная запись Time Machine.');};
  if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>TRACE_BYTES||!inRange(sourceBytes,1,LIMIT))fail();
  let r;try{r=JSON.parse(raw);}catch{fail();}
  if(raw!==JSON.stringify(r)+'\n'||r?.profile!=='genesis-typed-vm-v1'||
     !inRange(r.fuel_used,1,TRACE_FUEL)||typeof r.trace_truncated!=='boolean'||!Array.isArray(r.trace)||
     !inRange(r.trace.length,1,TRACE_LIMIT))fail();
  const cell=v=>(exactFields(v,['int'])&&signedI64(v.int))||(exactFields(v,['bool'])&&typeof v.bool==='boolean');
  const pos=e=>identifier(e.function)&&inRange(e.pc,0,4095)&&Array.isArray(e.span)&&e.span.length===2&&
    inRange(e.span[0],0,sourceBytes-1)&&inRange(e.span[1],1,sourceBytes)&&e.span[0]<e.span[1];
  const op=v=>{
    if(typeof v!=='string'||v.length>128)return false;
    if(['Add','Sub','Mul','Div','Rem','Neg','BitAnd','BitOr','BitXor','BitNot','Shl','Shr','Eq','Ne','Lt','Le','Gt','Ge','Ret','Not','Bool(true)','Bool(false)'].includes(v))return true;
    const m=/^(Const|Arg|Bind|Local|Call|BranchFalse)\(([^()]+)\)$/.exec(v);
    if(!m)return false;
    if(m[1]==='Const')return signedI64(m[2]);
    return /^(?:0|[1-9][0-9]{0,3})$/.test(m[2])&&inRange(Number(m[2]),0,m[1]==='Arg'?15:m[1]==='Call'?127:4095);
  };
  const keys=['profile','outcome','fuel_used','trace_truncated','trace'];
  if(r.outcome==='returned'){
    if(!exactFields(r,[...keys,'value'])||!cell(r.value))fail();
  }else if(r.outcome==='trapped'){
    if(!exactFields(r,[...keys,'trap'])||!exactFields(r.trap,['kind','function','pc','span'])||!pos(r.trap)||
       !['overflow','division_by_zero','invalid_shift','fuel_exhausted'].includes(r.trap.kind)||
       (r.trap.kind==='fuel_exhausted'&&r.fuel_used!==TRACE_FUEL))fail();
  }else fail();
  let cells=0,previous=null;const pending=[];
  for(const event of r.trace){
    if(!exactFields(event,['function','pc','span','op','phase','depth','fuel_used','stack','locals'])||
       !pos(event)||!op(event.op)||!['before','after'].includes(event.phase)||!inRange(event.depth,1,32)||
       !inRange(event.fuel_used,0,r.fuel_used)||!Array.isArray(event.stack)||event.stack.length>4096||
       !Array.isArray(event.locals)||event.locals.length>4096||!event.stack.every(cell)||!event.locals.every(cell))fail();
    cells+=event.stack.length+event.locals.length;if(cells>65536)fail();
    if(!previous){
      if(event.function!=='main'||event.pc!==0||event.depth!==1||event.phase!=='before'||event.fuel_used!==0)fail();
    }else if(event.fuel_used<previous.fuel_used)fail();
    if(event.phase==='before'){
      if(event.depth!==pending.length+1)fail();
      if(previous){
        if(previous.phase==='before'){
          if(!previous.op.startsWith('Call(')||event.pc!==0||event.fuel_used!==previous.fuel_used+1)fail();
        }else if(event.fuel_used!==previous.fuel_used)fail();
      }
      pending.push(event);
    }else{
      const before=pending.pop();
      if(!before||before.depth!==event.depth||before.function!==event.function||before.pc!==event.pc||
         before.op!==event.op||JSON.stringify(before.span)!==JSON.stringify(event.span)||
         event.fuel_used!==previous.fuel_used+(previous.phase==='before'?1:0))fail();
    }
    previous=event;
  }
  if(!r.trace_truncated){
    if(r.outcome==='returned'){
      if(pending.length||previous.phase!=='after'||previous.op!=='Ret'||previous.depth!==1||
         previous.function!=='main'||previous.fuel_used!==r.fuel_used)fail();
    }else if(previous.phase!=='before'||previous.function!==r.trap.function||previous.pc!==r.trap.pc||
       JSON.stringify(previous.span)!==JSON.stringify(r.trap.span)||
       r.fuel_used!==previous.fuel_used+(r.trap.kind==='fuel_exhausted'?0:1))fail();
  }
  return r;
}
async function recordTypedTimeline(binary,text){
  const started=Date.now();
  const fail=stderr=>({ok:false,profile:'typed',report:null,stderr,elapsed:Date.now()-started});
  try{validateText(text);if(!text||typeof binary!=='string'||!binary)return fail('Нет исходника или DUR Genesis.');}
  catch{return fail('Исходник превышает 64 КиБ.');}
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio-trace-'));
  try{
    const source=path.join(dir,'buffer.dur');await fs.writeFile(source,text,{flag:'wx',mode:0o600});
    const result=await new Promise(resolve=>execFile(path.resolve(binary),['typed','run',source,'--fuel',String(TRACE_FUEL),'--trace',String(TRACE_LIMIT)],{
      cwd:dir,timeout:10000,maxBuffer:TRACE_BYTES,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(result.error||result.stderr.length||result.stdout.length>TRACE_BYTES)return fail('Запись VM отклонена или прервана.');
    const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(result.stdout);
    return {ok:true,profile:'typed',report:validateTypedTimeline(raw,Buffer.byteLength(text,'utf8')),stderr:'',elapsed:Date.now()-started};
  }catch{return fail('Запись VM недоступна или некорректна.');}
  finally{await fs.rm(dir,{recursive:true,force:true});}
}

// Exact typed-check diagnostics only. A parser byte point is preserved
// if it is in range and lies on a UTF-8 scalar boundary; semantic errors
// without a compiler position are deliberately not given one.
function classifyTypedDiagnostic(exitCode,stdout,stderr,source){
  const base={profile:'typed',status:'unavailable',message:'Проверка IR8 недоступна.',byte:null,functions:null};
  if(typeof source!=='string'||typeof stdout!=='string'||typeof stderr!=='string'||
     Buffer.byteLength(source,'utf8')>LIMIT||Buffer.byteLength(stdout,'utf8')>4096||Buffer.byteLength(stderr,'utf8')>4096)return base;
  if(exitCode===0&&stderr===''){
    const match=/^OK DURIR 8 i64-bool-checked \(([1-9][0-9]{0,2}) functions; no machine certification\)\r?\n$/.exec(stdout);
    if(match&&match[0]===stdout&&inRange(Number(match[1]),1,128))return {...base,status:'valid',message:'OK DURIR 8 i64-bool-checked',functions:Number(match[1])};
  }else if(exitCode===1&&stdout===''){
    const match=/^DUR Genesis: ([^\r\n\x00-\x1f\x7f]{1,2048})\r?\n$/.exec(stderr);
    if(!match||match[0]!==stderr)return base;
    const message=match[1];
    // Known compiler diagnostic families only; never export OS errors,
    // temp paths, arbitrary child diagnostics or partial output.
    const parsed=/^byte (0|[1-9][0-9]{0,5}): (.+)$/.exec(message);
    if(parsed){
      const offset=Number(parsed[1]),bytes=Buffer.from(source,'utf8');
      if(offset<=bytes.length&&(offset===bytes.length||(bytes[offset]&0xc0)!==0x80))
        return {...base,status:'invalid',message,byte:offset};
      return {...base,status:'invalid',message};
    }
    if(/^IR8(?: |:)/.test(message)||/^[A-Za-z_][A-Za-z0-9_]{0,127}: .+/.test(message)||
       ['missing int main()','entry point must be int main() or int64 main()'].includes(message)||
       /^duplicate top-level name: [A-Za-z_][A-Za-z0-9_]{0,127}$/.test(message))
      return {...base,status:'invalid',message};
  }
  return base;
}
async function diagnoseTyped(binary,text){
  const started=Date.now();
  const fail=()=>({...classifyTypedDiagnostic(-1,'','',text),elapsed:Date.now()-started});
  try{validateText(text);if(typeof binary!=='string'||!binary||new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(Buffer.from(text))!==text)return fail();}
  catch{return fail();}
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio-diagnostic-'));
  try{
    const source=path.join(dir,'buffer.dur');await fs.writeFile(source,text,{flag:'wx',mode:0o600});
    const result=await new Promise(resolve=>execFile(path.resolve(binary),['typed','check',source],{
      cwd:dir,timeout:10000,maxBuffer:4096,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(result.error&&(result.error.code!==1||result.error.killed||result.error.signal))return fail();
    const decode=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
    const out=decode.decode(result.stdout),err=decode.decode(result.stderr);
    if(out.includes(dir)||err.includes(dir))return fail();
    return {...classifyTypedDiagnostic(result.error?1:0,out,err,text),elapsed:Date.now()-started};
  }catch{return fail();}
  finally{await fs.rm(dir,{recursive:true,force:true});}
}

async function executeTyped(binary, mode, text) {
  validateText(text);
  if (!['check','run'].includes(mode)) throw Error('Неизвестная команда.');
  const started=Date.now();
  if (typeof binary!=='string'||!binary) return typedError('DUR Genesis недоступен.',started);
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'dur-typed-'));
  try {
    const source=path.join(dir,'buffer.dur');
    await fs.writeFile(source,text,{flag:'wx',mode:0o600});
    const args=mode==='check'?['typed','check',source]:['typed','run',source,'--fuel','65536','--trace','0'];
    return await new Promise(resolve=>execFile(path.resolve(binary),args,{
      cwd:dir,timeout:10000,maxBuffer:TYPED_RESULT_LIMIT,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>{
      if(error&&(error.code!==1||error.killed||error.signal))
        return resolve(typedError('Запуск IR8 прерван или недоступен.',started));
      let out,err;
      try{
        const decoder=new TextDecoder('utf-8',{fatal:true});
        out=decoder.decode(stdout);err=decoder.decode(stderr);
      }catch{ return resolve(typedError('Некорректная кодировка результата IR8.',started)); }
      resolve({...classifyTypedResult(mode,error?1:0,out,err,Buffer.byteLength(text,'utf8')),elapsed:Date.now()-started});
    }));
  } finally {await fs.rm(dir,{recursive:true,force:true});}
}

// Explicit selected main() pure typed IR8 static envelope and optional VM run.
// The slot budget counts logical scalar values, NOT process memory bytes.
function validShieldBudget(v){return typeof v==='string'&&/^[1-9][0-9]{0,4}$/.test(v)&&Number(v)<=65536;}
function validateShieldSlots(raw,fuel,slots){
  const fail=()=>{throw Error('Invalid Shield slot report');};
  if(!validShieldBudget(fuel)||!validShieldBudget(slots)||typeof raw!=='string'||Buffer.byteLength(raw)>16384)fail();
  let r;try{r=JSON.parse(raw);}catch{fail();}
  const fields=['profile','scope','function','effects','capabilities','max_fuel','max_call_depth','max_frame_stack','max_frame_locals','budget','slot_budget','max_live_scalar_slots'];
  if(!exactFields(r,fields)||raw!==JSON.stringify(r)+'\n'||r.profile!=='genesis-typed-shield-v1'||
     r.scope!=='admitted pure typed scalar IR; not OS isolation'||r.function!=='main'||
     !Array.isArray(r.effects)||r.effects.length||!Array.isArray(r.capabilities)||r.capabilities.length||
     r.budget!==Number(fuel)||r.slot_budget!==Number(slots)||!inRange(r.max_fuel,1,r.budget)||
     !inRange(r.max_call_depth,1,32)||!inRange(r.max_frame_stack,1,4096)||!inRange(r.max_frame_locals,0,4096)||
     !inRange(r.max_live_scalar_slots,1,r.slot_budget))fail();
  return r;
}
function validateShieldRun(raw,plan,sourceBytes){
  const fail=()=>{throw Error('Invalid Shield VM report');};
  if(typeof raw!=='string'||Buffer.byteLength(raw)>16384)fail();
  let r;try{r=JSON.parse(raw);}catch{fail();}
  const fields=['profile','outcome',r?.outcome==='returned'?'value':'trap','fuel_used','trace_truncated','trace','slot_budget','static_live_scalar_slots','peak_live_scalar_slots'];
  if(!exactFields(r,fields)||raw!==JSON.stringify(r)+'\n'||r.profile!=='genesis-typed-vm-v1'||
     r.slot_budget!==plan.slot_budget||r.static_live_scalar_slots!==plan.max_live_scalar_slots||
     !inRange(r.peak_live_scalar_slots,1,r.static_live_scalar_slots)||!inRange(r.fuel_used,1,plan.max_fuel)||
     r.trace_truncated!==false||!Array.isArray(r.trace)||r.trace.length)fail();
  if(r.outcome==='returned'){if(!exactFields(r.value,['int'])||!signedI64(r.value.int))fail();}
  else if(r.outcome==='trapped'){
    const t=r.trap;
    if(!exactFields(t,['kind','function','pc','span'])||!['overflow','division_by_zero','invalid_shift'].includes(t.kind)||
       !identifier(t.function)||!inRange(t.pc,0,4095)||!Array.isArray(t.span)||t.span.length!==2||
       !inRange(t.span[0],0,sourceBytes-1)||!inRange(t.span[1],1,sourceBytes)||t.span[0]>=t.span[1])fail();
  }else fail();
  return r;
}
async function runTypedShield(binary,mode,text,fuel,slots,stillCurrent){
  const started=Date.now(),failed=message=>({ok:false,status:'error',plan:null,run:null,message,elapsed:Date.now()-started});
  if(!['check','run'].includes(mode)||!validShieldBudget(fuel)||!validShieldBudget(slots)||typeof stillCurrent!=='function'||
     typeof binary!=='string'||!binary)return failed('Некорректный запрос Shield.');
  validateText(text);
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'dur-shield-slots-'));
  try{
    const source=path.join(dir,'buffer.dur');await fs.writeFile(source,text,{flag:'wx',mode:0o600});
    const invoke=args=>new Promise(resolve=>execFile(path.resolve(binary),args,{
      cwd:dir,timeout:10000,maxBuffer:16384,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    const decode=x=>new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(x);
    if(!await stillCurrent())return failed('Снимок устарел.');
    const shield=await invoke(['typed','shield',source,'--function','main','--budget',fuel,'--slot-budget',slots]);
    if(!await stillCurrent())return failed('Снимок устарел.');
    if(shield.error||shield.stderr.length||shield.stdout.length>16384){
      if(shield.error?.code===1&&!shield.error.killed&&!shield.error.signal&&!shield.stdout.length){
        const m=/^DUR Genesis: Shield: static (fuel|live scalar slot) bound ([0-9]{1,16}) exceeds budget ([0-9]{1,5})\r?\n$/.exec(decode(shield.stderr));
        if(m&&m[3]===(m[1]==='fuel'?fuel:slots)&&BigInt(m[2])>BigInt(m[3]))
          return failed((m[1]==='fuel'?'Верхняя граница fuel: ':'Верхняя граница логических слотов: ')+m[2]+' > '+m[3]+'. VM не запущена.');
      }
      return failed('Shield не подтвердил снимок. VM не запущена.');
    }
    const plan=validateShieldSlots(decode(shield.stdout),fuel,slots);
    if(mode==='check')return {ok:true,status:'checked',plan,run:null,message:'',elapsed:Date.now()-started};
    if(!await stillCurrent())return failed('Снимок устарел.');
    const vm=await invoke(['typed','run',source,'--function','main','--fuel',fuel,'--slot-budget',slots]);
    if(!await stillCurrent())return failed('Снимок устарел.');
    if(vm.error||vm.stderr.length||vm.stdout.length>16384)return failed('VM не вернула подтверждённый результат.');
    const run=validateShieldRun(decode(vm.stdout),plan,Buffer.byteLength(text,'utf8'));
    return {ok:true,status:run.outcome,plan,run,message:'',elapsed:Date.now()-started};
  }catch{return failed('Не удалось получить подтверждённый результат Shield/VM.');}
  finally{await fs.rm(dir,{recursive:true,force:true});}
}

function classifyProjectTestResult(exitCode, stdout, stderr, profile='legacy') {
  const err = typeof stderr === 'string' ? stderr.slice(0,4096) : '';
  try {
    const report = validateProjectTestReport(stdout,profile);
    if (report.status === 'passed' && exitCode === 0 && stderr === '')
      return { ok:true, status:'passed', report, stderr:'' };
    const failure=profile==='typed'?'DUR Genesis: DPM: typed project tests failed':'DUR Genesis: DPM: project tests failed';
    if (report.status === 'failed' && exitCode === 1 &&
      [failure+'\n',failure+'\r\n'].includes(stderr))
      return { ok:false, status:'failed', report, stderr:err };
  } catch { /* Do not expose malformed or partial child output. */ }
  return { ok:false, status:'error', report:null, stderr:err || 'DUR Genesis не вернул корректный отчёт тестов.' };
}

function testError(message, started) {
  return { ok:false, status:'error', report:null, stderr:message, elapsed:Date.now()-started };
}

// Called only by trusted main with its bundled compiler (or existing
// development-only override) and the user's explicitly selected root.
// Renderer never supplies executable, args, or filesystem path. Use the
// trusted compiler directory as cwd, not the possibly untrusted project.
// This is a fixed bounded read-only DPM command, not shell/native execution.
async function runProjectTests(binary, selectedRoot, profile='legacy') {
  const started = Date.now();
  if (!['legacy','typed'].includes(profile)) return testError('Неизвестный профиль проекта.',started);
  if (typeof binary !== 'string' || !binary || typeof selectedRoot !== 'string' ||
      !path.isAbsolute(selectedRoot))
    return testError('Сначала выбери папку проекта и установи DUR Genesis.',started);
  let executable, root;
  try {
    const file = path.resolve(binary), folder = path.resolve(selectedRoot);
    const fileBefore = await fs.lstat(file,{bigint:true}), rootBefore = await fs.lstat(folder,{bigint:true});
    if (!fileBefore.isFile() || !rootBefore.isDirectory())
      return testError('Нужны обычный компилятор и папка проекта без ссылки.',started);
    executable = await fs.realpath(file);
    root = await fs.realpath(folder);
    // Main already acquired a canonical selected folder. Never follow a
    // newly introduced alias of that path. Identity is compared again near
    // launch; this is not a general concurrent-filesystem sandbox.
    if (root !== folder) return testError('Путь проекта изменился.',started);
    const fileAfter = await fs.lstat(executable,{bigint:true}), rootAfter = await fs.lstat(root,{bigint:true});
    if (!fileAfter.isFile() || !rootAfter.isDirectory() ||
      fileAfter.dev !== fileBefore.dev || fileAfter.ino !== fileBefore.ino ||
      rootAfter.dev !== rootBefore.dev || rootAfter.ino !== rootBefore.ino)
      return testError('Путь компилятора или проекта изменился.',started);
  } catch {
    return testError('DUR Genesis или выбранная папка недоступны.',started);
  }
  const args=profile==='typed'?['typed','project','test',root]:['project','test',root];
  return new Promise(resolve => execFile(executable,args, {
    cwd:path.dirname(executable),timeout:10000,maxBuffer:TEST_REPORT_LIMIT,
    windowsHide:true,encoding:'buffer',shell:false
  },(error,stdout,stderr)=>{
    // Timeout, signal, spawn, or maxBuffer failure is not an ordinary
    // test failure; discard all child output even if it happens to parse.
    if (error && (error.code !== 1 || error.killed || error.signal))
      return resolve(testError('Запуск тестов DUR Genesis прерван или недоступен.',started));
    let out, err;
    try {
      if (stdout.length > TEST_REPORT_LIMIT || stderr.length > TEST_REPORT_LIMIT)
        return resolve(testError('Отчёт тестов превышает допустимый размер.',started));
      const decode = new TextDecoder('utf-8',{fatal:true});
      out = decode.decode(stdout);
      err = decode.decode(stderr);
    } catch { return resolve(testError('Некорректная кодировка отчёта тестов.',started)); }
    resolve({...classifyProjectTestResult(error ? 1 : 0,out,err,profile),elapsed:Date.now()-started});
  }));
}

// DPM inventory comes only from the actual compiler's verified locked
// snapshot. It is not a renderer filesystem crawl or a lock repair.
const INVENTORY_LIMIT=16384;
function validateProjectInventory(raw) {
  const fail=()=>{throw Error('Некорректный отчёт состава DPM.');};
  if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>INVENTORY_LIMIT)fail();
  let r;try{r=JSON.parse(raw);}catch{fail();}
  if(raw!==JSON.stringify(r)+'\n'&&raw!==JSON.stringify(r)+'\r\n')fail();
  const sha=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
  if(!exactFields(r,['profile','project','version','manifest_format','lock_verified','manifest_sha256','ir_sha256','lock_sha256','sources'])||
     r.profile!=='genesis-typed-project-inventory-v1'||!projectName(r.project)||!versionName(r.version)||
     ![2,3].includes(r.manifest_format)||r.lock_verified!==true||
     !sha(r.manifest_sha256)||!sha(r.ir_sha256)||!sha(r.lock_sha256)||!Array.isArray(r.sources)||
     (r.manifest_format===2?r.sources.length!==1:!inRange(r.sources.length,2,8)))fail();
  let previous='';const files=new Set();
  for(let i=0;i<r.sources.length;i++){
    const entry=r.sources[i];
    if(!exactFields(entry,['file','sha256'])||typeof entry.file!=='string'||!entry.file.endsWith('.dur')||
       !projectName(entry.file.slice(0,-4))||!sha(entry.sha256)||files.has(entry.file))fail();
    // Entry first, auxiliaries strictly sorted; entry itself need not sort
    // earlier than the auxiliary basenames.
    if(i>1&&entry.file<=previous)fail();
    if(i>0)previous=entry.file;
    files.add(entry.file);
  }
  return r;
}
async function runProjectInventory(binary,selectedRoot) {
  const started=Date.now();
  const failure=stderr=>({ok:false,status:'error',report:null,stderr,elapsed:Date.now()-started});
  if(typeof binary!=='string'||!binary||typeof selectedRoot!=='string'||!path.isAbsolute(selectedRoot))
    return failure('Сначала выбери проект и установи DUR Genesis.');
  let executable,root;
  try{
    const file=path.resolve(binary),folder=path.resolve(selectedRoot);
    const fileBefore=await fs.lstat(file,{bigint:true}),rootBefore=await fs.lstat(folder,{bigint:true});
    if(!fileBefore.isFile()||!rootBefore.isDirectory())return failure('Нужны обычный компилятор и папка проекта.');
    executable=await fs.realpath(file);root=await fs.realpath(folder);
    if(root!==folder)return failure('Путь выбранного проекта изменился.');
    const fileAfter=await fs.lstat(executable,{bigint:true}),rootAfter=await fs.lstat(root,{bigint:true});
    if(!fileAfter.isFile()||!rootAfter.isDirectory()||fileAfter.dev!==fileBefore.dev||fileAfter.ino!==fileBefore.ino||
       rootAfter.dev!==rootBefore.dev||rootAfter.ino!==rootBefore.ino)return failure('Путь компилятора или проекта изменился.');
  }catch{return failure('DUR Genesis или выбранная папка недоступны.');}
  return new Promise(resolve=>execFile(executable,['typed','project','inventory',root],{
    cwd:path.dirname(executable),timeout:10000,maxBuffer:INVENTORY_LIMIT,windowsHide:true,encoding:'buffer',shell:false
  },(error,stdout,stderr)=>{
    if(error&&(error.code!==1||error.killed||error.signal))return resolve(failure('Проверка состава прервана или недоступна.'));
    try{
      if(stdout.length>INVENTORY_LIMIT||stderr.length>INVENTORY_LIMIT)return resolve(failure('Отчёт состава слишком большой.'));
      const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
      const out=decoder.decode(stdout),err=decoder.decode(stderr);
      // CLI may report a filesystem error or private absolute path. Never
      // return raw stderr or a partial report to renderer.
      if(error)return resolve(failure(err.includes('lock mismatch')?'Данные проекта не совпадают с dur.lock.':
        'Не удалось подтвердить dur.lock и состав Typed DPM.'));
      if(err!=='')return resolve(failure('Некорректный результат состава.'));
      const report=validateProjectInventory(out);
      return resolve({ok:true,status:'locked',report,stderr:'',elapsed:Date.now()-started});
    }catch{return resolve(failure('Некорректный отчёт состава DPM.'));}
  }));
}

// Layout-only DPM preflight: independent exact bounded source snapshot,
// no lock/artifact read, no type check, no source writes.
const fmtSha=x=>require('node:crypto').createHash('sha256').update(x).digest('hex');
async function fmtRead(file,limit){
  const before=await fs.lstat(file,{bigint:true});
  if(!before.isFile()||before.size>BigInt(limit))throw Error('Файл недоступен или слишком большой.');
  const c=require('node:fs').constants,handle=await fs.open(file,c.O_RDONLY|(c.O_NOFOLLOW||0)|(c.O_NONBLOCK||0));
  try{
    const st=await handle.stat({bigint:true});
    if(!st.isFile()||st.dev!==before.dev||st.ino!==before.ino||st.size!==before.size)throw Error('Файл изменился.');
    const b=Buffer.alloc(Number(st.size)+1);let n=0;
    while(n<b.length){const r=await handle.read(b,n,b.length-n,n);if(!r.bytesRead)break;n+=r.bytesRead;}
    const end=await handle.stat({bigint:true}),named=await fs.lstat(file,{bigint:true});
    if(n!==Number(st.size)||!named.isFile()||end.size!==st.size||end.mtimeNs!==st.mtimeNs||end.ctimeNs!==st.ctimeNs||named.dev!==st.dev||named.ino!==st.ino||named.size!==st.size||named.mtimeNs!==st.mtimeNs||named.ctimeNs!==st.ctimeNs)throw Error('Файл изменился.');
    const bytes=b.subarray(0,n);new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);return bytes;
  }finally{await handle.close();}
}
async function formatSnapshot(root){
  const raw=await fmtRead(path.join(root,'dur.project'),1024);
  const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(raw);
  if(!text.endsWith('\n'))throw Error('Манифест.');
  const lines=text.slice(0,-1).split('\n'),version=lines[0]==='DURPROJECT 2'?2:lines[0]==='DURPROJECT 3'?3:0;
  if(!version||lines[3]!=='profile typed'||!lines[1]?.startsWith('name ')||!lines[2]?.startsWith('version ')||!lines[4]?.startsWith('entry '))throw Error('Манифест.');
  const project=lines[1].slice(5),release=lines[2].slice(8),files=[lines[4].slice(6)];
  if(!projectName(project)||!versionName(release)||(version===2?lines.length!==5:lines.length<6||lines.length>12))throw Error('Манифест.');
  for(const line of lines.slice(5)){if(!line.startsWith('module '))throw Error('Манифест.');files.push(line.slice(7));}
  const seen=new Set();let budget=65536;const sources=[];
  for(let i=0;i<files.length;i++){
    const file=files[i];
    if(!file.endsWith('.dur')||!projectName(file.slice(0,-4))||seen.has(file)||(i>1&&files[i-1]>=file))throw Error('Манифест.');
    seen.add(file);budget-=i?1:0;if(budget<0)throw Error('Лимит.');
    const bytes=await fmtRead(path.join(root,file),budget);budget-=bytes.length;
    sources.push({file,source_sha256:fmtSha(bytes)});
  }
  return {project,version:release,manifest_format:version,manifest_sha256:fmtSha(raw),sources};
}
function validateProjectFormat(raw,exit,expected){
  const fail=()=>{throw Error('Некорректный отчёт формата DPM.');};
  if(typeof raw!=='string'||Buffer.byteLength(raw)>16384)fail();
  let r;try{r=JSON.parse(raw);}catch{fail();}
  if(raw!==JSON.stringify(r)+'\n'&&raw!==JSON.stringify(r)+'\r\n')fail();
  const sha=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
  if(!exactFields(r,['profile','project','version','manifest_format','manifest_sha256','clean','sources','scope','lock_checked','type_checked','wrote_files'])||
     r.profile!=='genesis-typed-project-fmt-check-v1'||r.project!==expected.project||r.version!==expected.version||r.manifest_format!==expected.manifest_format||r.manifest_sha256!==expected.manifest_sha256||
     r.scope!=='layout-only'||r.lock_checked!==false||r.type_checked!==false||r.wrote_files!==false||typeof r.clean!=='boolean'||exit!==(r.clean?0:1)||!Array.isArray(r.sources)||r.sources.length!==expected.sources.length)fail();
  for(let i=0;i<r.sources.length;i++){
    const row=r.sources[i],x=expected.sources[i];
    if(!exactFields(row,['file','status','source_sha256','formatted_sha256'])||row.file!==x.file||row.source_sha256!==x.source_sha256||
      !sha(row.formatted_sha256)||!['clean','format_needed'].includes(row.status)||(row.status==='clean')!==(row.source_sha256===row.formatted_sha256))fail();
  }
  if(r.clean!==r.sources.every(x=>x.status==='clean'))fail();return r;
}
async function runProjectFormat(binary,selectedRoot,stillCurrent=()=>true){
  const started=Date.now(),fail=stderr=>({ok:false,status:'error',report:null,stderr,elapsed:Date.now()-started});
  if(typeof binary!=='string'||!binary||typeof selectedRoot!=='string'||!path.isAbsolute(selectedRoot)||typeof stillCurrent!=='function')return fail('Сначала выбери проект и установи DUR Genesis.');
  try{
    const file=path.resolve(binary),folder=path.resolve(selectedRoot),fileBefore=await fs.lstat(file,{bigint:true}),rootBefore=await fs.lstat(folder,{bigint:true});
    if(!fileBefore.isFile()||!rootBefore.isDirectory())return fail('Нужны обычный компилятор и папка проекта.');
    const exe=await fs.realpath(file),root=await fs.realpath(folder);
    const same=async()=>{const f=await fs.lstat(exe,{bigint:true}),r=await fs.lstat(root,{bigint:true});return root===folder&&f.isFile()&&r.isDirectory()&&f.dev===fileBefore.dev&&f.ino===fileBefore.ino&&r.dev===rootBefore.dev&&r.ino===rootBefore.ino&&await stillCurrent();};
    if(!await same())return fail('Проект изменился.');
    const before=await formatSnapshot(root);
    if(!await same())return fail('Проект изменился.');
    const child=await new Promise(resolve=>execFile(exe,['typed','project','fmt-check',root],{cwd:path.dirname(exe),timeout:10000,maxBuffer:16384,encoding:'buffer',shell:false,windowsHide:true},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    const {error,stdout,stderr}=child;
    if(error&&(error.code!==1||error.killed||error.signal))return fail('Проверка формата прервана.');
    const decode=x=>new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(x),err=decode(stderr),code=error?1:0;
    if(code===0?err!=='':!/^DUR Genesis: DPM: typed project needs formatting\r?\n$/.test(err))return fail('Компилятор не подтвердил формат.');
    const report=validateProjectFormat(decode(stdout),code,before);
    if(!await same()||JSON.stringify(await formatSnapshot(root))!==JSON.stringify(before)||!await same())return fail('Снимок проекта изменился.');
    return {ok:report.clean,status:report.clean?'clean':'format_needed',report,stderr:'',elapsed:Date.now()-started};
  }catch{return fail('Не удалось подтвердить формат сохранённых источников Typed DPM.');}
}
const DOC_LIMIT=65536;
function validateProjectDoc(raw,inventory){
  const prefix=`# ${inventory.project} ${inventory.version}\n\nTyped DPM function reference (DURPROJECT ${inventory.manifest_format}).\n\nLock SHA-256: \`${inventory.lock_sha256}\`\n\n## Sources\n\n${inventory.sources.map(x=>'- \`'+x.file+'\`\n').join('')}\n## Lowered functions\n\nConcrete IR signatures, including generated helpers when present.\n\n`;
  if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>DOC_LIMIT||!raw.startsWith(prefix)||!raw.endsWith('\n'))throw Error('Invalid document');
  const lines=raw.slice(prefix.length,-1).split('\n'), ident='[A-Za-z_][A-Za-z0-9_]{0,127}', type='(?:i64|bool)';
  const param=ident+': '+type, pattern=new RegExp('^- \`'+ident+'\\((?:'+param+'(?:, '+param+')*)?\\) -> '+type+'\`$');
  if(lines.length<1||lines.length>128||lines.some(x=>!pattern.test(x)))throw Error('Invalid signatures');
  return raw;
}
async function runProjectDocCommand(binary,selectedRoot,inventory) {
  const started=Date.now();
  const failure=stderr=>({ok:false,status:'error',report:null,stderr,elapsed:Date.now()-started});
  if(typeof binary!=='string'||!binary||typeof selectedRoot!=='string'||!path.isAbsolute(selectedRoot))
    return failure('Сначала выбери проект и установи DUR Genesis.');
  let executable,root;
  try{
    const file=path.resolve(binary),folder=path.resolve(selectedRoot);
    const fileBefore=await fs.lstat(file,{bigint:true}),rootBefore=await fs.lstat(folder,{bigint:true});
    if(!fileBefore.isFile()||!rootBefore.isDirectory())return failure('Нужны обычный компилятор и папка проекта.');
    executable=await fs.realpath(file);root=await fs.realpath(folder);
    if(root!==folder)return failure('Путь выбранного проекта изменился.');
    const fileAfter=await fs.lstat(executable,{bigint:true}),rootAfter=await fs.lstat(root,{bigint:true});
    if(!fileAfter.isFile()||!rootAfter.isDirectory()||fileAfter.dev!==fileBefore.dev||fileAfter.ino!==fileBefore.ino||
       rootAfter.dev!==rootBefore.dev||rootAfter.ino!==rootBefore.ino)return failure('Путь компилятора или проекта изменился.');
  }catch{return failure('DUR Genesis или выбранная папка недоступны.');}
  return new Promise(resolve=>execFile(executable,['typed','project','doc',root],{
    cwd:path.dirname(executable),timeout:10000,maxBuffer:DOC_LIMIT,windowsHide:true,encoding:'buffer',shell:false
  },(error,stdout,stderr)=>{
    if(error&&(error.code!==1||error.killed||error.signal))return resolve(failure('Проверка состава прервана или недоступна.'));
    try{
      if(stdout.length>DOC_LIMIT||stderr.length>DOC_LIMIT)return resolve(failure('Отчёт состава слишком большой.'));
      const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
      const out=decoder.decode(stdout),err=decoder.decode(stderr);
      // CLI may report a filesystem error or private absolute path. Never
      // return raw stderr or a partial report to renderer.
      if(error)return resolve(failure(err.includes('lock mismatch')?'Данные проекта не совпадают с dur.lock.':
        'Не удалось подтвердить dur.lock и состав Typed DPM.'));
      if(err!=='')return resolve(failure('Некорректный результат состава.'));
      const report=validateProjectDoc(out,inventory);
      return resolve({ok:true,status:'locked',report,stderr:'',elapsed:Date.now()-started});
    }catch{return resolve(failure('Некорректный отчёт состава DPM.'));}
  }));
}

async function runProjectDoc(binary,root){
  const started=Date.now(),failed=()=>({ok:false,status:'error',report:null,stderr:'Не удалось получить подтверждённую документацию Typed DPM.',elapsed:Date.now()-started});
  const before=await runProjectInventory(binary,root);
  if(!before.ok)return failed();
  const result=await runProjectDocCommand(binary,root,before.report);
  if(!result.ok)return failed();
  const after=await runProjectInventory(binary,root);
  if(!after.ok||JSON.stringify(after.report)!==JSON.stringify(before.report))return failed();
  return {...result,elapsed:Date.now()-started};
}

// Read-only independent pin verification. The supplied expected digest is
// never inferred from the current lock/inventory and the project is not run.
function validProjectPin(sha,budget){
  return typeof sha==='string'&&/^[a-f0-9]{64}$/.test(sha)&&typeof budget==='string'&&
    /^[1-9][0-9]{0,4}$/.test(budget)&&Number(budget)<=65536;
}
function validateProjectVerification(raw,sha,budget){
  const fail=()=>{throw Error('Некорректный отчёт проверки проекта.');};
  if(!validProjectPin(sha,budget)||typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>16384)fail();
  let r;try{r=JSON.parse(raw);}catch{fail();}
  const fields=['profile','project','version','manifest_format','lock_sha256','ir_sha256','artifact_verified','scope','function','budget','max_fuel','max_call_depth','max_frame_stack','max_frame_locals','executed'];
  if(!exactFields(r,fields)||Object.keys(r).some((k,i)=>k!==fields[i])||JSON.stringify(r)+'\n'!==raw||
     r.profile!=='genesis-typed-project-verified-v1'||!projectName(r.project)||!versionName(r.version)||
     ![2,3].includes(r.manifest_format)||r.lock_sha256!==sha||typeof r.ir_sha256!=='string'||!/^[a-f0-9]{64}$/.test(r.ir_sha256)||
     r.artifact_verified!==true||r.executed!==false||r.scope!=='pure typed IR; not authentication or OS isolation'||r.function!=='main'||
     r.budget!==Number(budget)||!inRange(r.max_fuel,1,r.budget)||!inRange(r.max_call_depth,1,32)||
     !inRange(r.max_frame_stack,1,4096)||!inRange(r.max_frame_locals,0,4096))fail();
  return r;
}
async function verifyProjectPinned(binary,selectedRoot,sha,budget,stillCurrent){
  const started=Date.now();
  const fail=stderr=>({ok:false,status:'error',report:null,stderr,elapsed:Date.now()-started});
  if(!validProjectPin(sha,budget)||typeof binary!=='string'||!binary||typeof selectedRoot!=='string'||
     !path.isAbsolute(selectedRoot)||typeof stillCurrent!=='function')return fail('Нужны независимый SHA-256 и бюджет 1–65536.');
  let executable,root;
  try{
    const file=path.resolve(binary),folder=path.resolve(selectedRoot);
    const fileBefore=await fs.lstat(file,{bigint:true}),rootBefore=await fs.lstat(folder,{bigint:true});
    if(!fileBefore.isFile()||!rootBefore.isDirectory())return fail('Компилятор или папка недоступны.');
    executable=await fs.realpath(file);root=await fs.realpath(folder);
    if(root!==folder)return fail('Путь выбранного проекта изменился.');
    const fileAfter=await fs.lstat(executable,{bigint:true}),rootAfter=await fs.lstat(root,{bigint:true});
    if(!fileAfter.isFile()||!rootAfter.isDirectory()||fileAfter.dev!==fileBefore.dev||fileAfter.ino!==fileBefore.ino||
       rootAfter.dev!==rootBefore.dev||rootAfter.ino!==rootBefore.ino||!await stillCurrent())return fail('Проект или буфер изменился.');
    const child=await new Promise(resolve=>execFile(executable,['typed','project','verify',root,'--lock-sha256',sha,'--budget',budget],{
      cwd:path.dirname(executable),timeout:10000,maxBuffer:16384,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(!await stillCurrent())return fail('Проект или буфер изменился во время проверки.');
    if(child.stdout.length>16384||child.stderr.length>16384)return fail('Отчёт слишком большой.');
    const decode=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
    const out=decode.decode(child.stdout),err=decode.decode(child.stderr);
    if(child.error){
      if(child.error.code===1&&!child.error.killed&&!child.error.signal&&out===''){
        if(err.includes('independently pinned lock SHA256 mismatch'))return fail('SHA-256 не совпадает с заданным pin.');
        if(err.includes('budget')||err.includes('fuel'))return fail('Бюджет не покрывает подтверждённую верхнюю границу ресурсов.');
      }
      return fail('Проверка отклонена. Проверь dur.lock, project.durir и исходники.');
    }
    if(err!=='')return fail('Некорректный результат проверки.');
    return {ok:true,status:'verified',report:validateProjectVerification(out,sha,budget),stderr:'',elapsed:Date.now()-started};
  }catch{return fail('Не удалось подтвердить сборку проекта.');}
}

// A picked immutable package is admitted by the actual CLI using an independent
// pin, bounded VM budget, and no extraction or write. The report is not a signature.
const PACKAGE_LIMIT=512*1024;
function validatePackageRun(raw,sha,budget){
  const fail=()=>{throw Error('Некорректный результат пакета.');};
  if(!validProjectPin(sha,budget)||typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>16384)fail();
  let r;try{r=JSON.parse(raw);}catch{fail();}
  const fields=['profile','project','version','package_sha256','lock_sha256','ir_sha256','signature_verified','scope','budget','max_fuel','max_call_depth','max_frame_stack','max_frame_locals','executed','outcome',r?.outcome==='returned'?'value':'trap','fuel_used'];
  if(!exactFields(r,fields)||Object.keys(r).some((k,i)=>k!==fields[i])||raw!==JSON.stringify(r)+'\n'||
     r.profile!=='genesis-typed-package-run-v1'||!projectName(r.project)||!versionName(r.version)||
     r.package_sha256!==sha||![r.lock_sha256,r.ir_sha256].every(x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x))||
     r.signature_verified!==false||r.scope!=='pure typed IR; not authentication or OS isolation'||r.executed!==true||
     r.budget!==Number(budget)||!inRange(r.max_fuel,1,r.budget)||!inRange(r.max_call_depth,1,32)||
     !inRange(r.max_frame_stack,1,4096)||!inRange(r.max_frame_locals,0,4096)||!inRange(r.fuel_used,1,r.max_fuel))fail();
  if(r.outcome==='returned'){if(!exactFields(r.value,['int'])||!signedI64(r.value.int))fail();}
  else if(r.outcome==='trapped'){
    const t=r.trap;
    if(!exactFields(t,['kind','function','pc','span'])||!['overflow','division_by_zero','invalid_shift','fuel_exhausted'].includes(t.kind)||
       !identifier(t.function)||!inRange(t.pc,0,4095)||!Array.isArray(t.span)||t.span.length!==2||
       !inRange(t.span[0],0,65535)||!inRange(t.span[1],1,65536)||t.span[0]>=t.span[1]||
       (t.kind==='fuel_exhausted'&&r.fuel_used!==r.budget))fail();
  }else fail();
  return r;
}
async function runPinnedPackage(binary,file,sha,budget,stillCurrent){
  const started=Date.now(),failed=()=>({ok:false,report:null,status:'error',stderr:'Запуск не подтверждён: проверь pin, бюджет и пакет.',elapsed:Date.now()-started});
  if(!validProjectPin(sha,budget)||typeof binary!=='string'||!binary||typeof file!=='string'||!path.isAbsolute(file)||!file.endsWith('.durpkg')||typeof stillCurrent!=='function')return failed();
  try{
    const exe=path.resolve(binary),a=await fs.lstat(exe,{bigint:true}),b=await fs.lstat(file,{bigint:true});
    if(!a.isFile()||!b.isFile()||b.size>BigInt(PACKAGE_LIMIT)||await fs.realpath(exe)!==exe||await fs.realpath(file)!==file||!await stillCurrent())return failed();
    const child=await new Promise(resolve=>execFile(exe,['typed','package','run-verified',file,'--sha256',sha,'--budget',budget],{
      cwd:path.dirname(exe),timeout:10000,maxBuffer:16384,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(!await stillCurrent()||child.error||child.stderr.length||child.stdout.length>16384)return failed();
    const report=validatePackageRun(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(child.stdout),sha,budget);
    return {ok:true,status:report.outcome,report,stderr:'',elapsed:Date.now()-started};
  }catch{return failed();}
}

// Explicit first lock only. The compiler stages and publishes via exclusive
// hard link, never overwriting an existing file. Directory identity checks
// bound the normal path; they are not a concurrent-filesystem sandbox.
async function createProjectLock(binary,selectedRoot,stillCurrent) {
  const started=Date.now();
  const result=(status,stderr,report=null)=>({ok:status==='created',status,stderr,report,elapsed:Date.now()-started});
  if(typeof binary!=='string'||!binary||typeof selectedRoot!=='string'||!path.isAbsolute(selectedRoot)||
     typeof stillCurrent!=='function')return result('error','Выбери проект заново.');
  let executable,root;
  const absent=async()=>{try{await fs.lstat(path.join(root,'dur.lock'));return false;}catch(e){if(e.code==='ENOENT')return true;throw e;}};
  try{
    const file=path.resolve(binary),folder=path.resolve(selectedRoot);
    const fileBefore=await fs.lstat(file,{bigint:true}),rootBefore=await fs.lstat(folder,{bigint:true});
    if(!fileBefore.isFile()||!rootBefore.isDirectory())return result('error','Компилятор или папка недоступны.');
    executable=await fs.realpath(file);root=await fs.realpath(folder);
    if(root!==folder)return result('error','Путь проекта изменился.');
    if(!await absent())return result('exists','dur.lock уже существует. Перезапись запрещена.');
    const fileAfter=await fs.lstat(executable,{bigint:true}),rootAfter=await fs.lstat(root,{bigint:true});
    if(!fileAfter.isFile()||!rootAfter.isDirectory()||fileAfter.dev!==fileBefore.dev||fileAfter.ino!==fileBefore.ino||
       rootAfter.dev!==rootBefore.dev||rootAfter.ino!==rootBefore.ino||!await stillCurrent())
      return result('error','Проект или буфер изменился. Выбери папку заново.');
  }catch{return result('error','Невозможно безопасно начать создание lock.');}
  // From launch onwards, a timeout/stale view cannot guarantee absence of
  // a committed lock. Never retry or delete on uncertain result.
  let child;
  try{
    child=await new Promise(resolve=>execFile(executable,['typed','project','lock',root],{
      cwd:path.dirname(executable),timeout:10000,maxBuffer:16384,windowsHide:true,encoding:'buffer',shell:false
    },(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(!await stillCurrent())return result('unconfirmed','Проект или буфер изменился. Lock мог быть создан; проверь состав заново.');
    const decode=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
    const out=decode.decode(child.stdout),err=decode.decode(child.stderr);
    if(child.error){
      if(child.error.code===1&&!child.error.killed&&!child.error.signal&&out===''&&await absent())
        return result('error','Компилятор не создал lock. Проверь dur.project и исходники.');
      return result('unconfirmed','Создание не подтверждено. Проверь наличие dur.lock; перезапись запрещена.');
    }
    const match=/^Locked typed project ([a-z][a-z0-9_-]{0,63})\r?\n$/.exec(out);
    if(err!==''||!match)return result('unconfirmed','Не удалось подтвердить результат создания lock.');
    const inventory=await runProjectInventory(executable,root);
    if(!await stillCurrent()||!inventory.ok||inventory.report.project!==match[1])
      return result('unconfirmed','Lock мог быть создан, но проверка состава не прошла. Проверь проект.');
    return result('created','',inventory.report);
  }catch{return result('unconfirmed','Создание не подтверждено. Проверь наличие dur.lock; не повторяй вслепую.');}
}

// Source preview is bound to the exact previously verified inventory,
// not a renderer filename. Replay actual locked inventory before and after
// reading the one bounded reported regular file, and compare its raw SHA.
// This is a read-only snapshot, not an OS-level concurrent-filesystem lock.
async function previewProjectSource(binary,selectedRoot,expectedReport,index,stillCurrent) {
  const started=Date.now();
  const fail=stderr=>({ok:false,status:'error',file:null,sha256:null,text:'',stderr,elapsed:Date.now()-started});
  let expected;
  try{expected=validateProjectInventory(JSON.stringify(expectedReport)+'\n');}
  catch{return fail('Некорректный проверенный состав.');}
  if(!Number.isSafeInteger(index)||index<0||index>=expected.sources.length||typeof stillCurrent!=='function')
    return fail('Некорректный номер исходника.');
  const same=report=>report.ok&&report.status==='locked'&&JSON.stringify(report.report)===JSON.stringify(expected);
  try{
    if(!await stillCurrent())return fail('Снимок состава устарел.');
    if(!same(await runProjectInventory(binary,selectedRoot)))return fail('Lock или состав изменился. Проверь состав заново.');
    if(!await stillCurrent())return fail('Снимок состава устарел.');
    const entry=expected.sources[index];
    const bytes=await readImportSnapshot(path.join(selectedRoot,entry.file),'dur',LIMIT);
    const digest=require('node:crypto').createHash('sha256').update(bytes).digest('hex');
    if(digest!==entry.sha256)return fail('Исходник не совпадает с проверенным SHA-256.');
    if(!await stillCurrent())return fail('Снимок состава устарел.');
    if(!same(await runProjectInventory(binary,selectedRoot)))return fail('Lock или состав изменился. Проверь состав заново.');
    if(!await stillCurrent())return fail('Снимок состава устарел.');
    return {ok:true,status:'previewed',file:entry.file,sha256:digest,
      text:new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes),stderr:'',elapsed:Date.now()-started};
  }catch{return fail('Не удалось подтвердить или прочитать исходник.');}
}

async function indexProject(root) {
  const entries = [], skip = new Set(['node_modules','target','vendor','dist','build']);
  let truncated = false, visited = 0;
  async function visit(dir, depth) {
    if (depth > 8 || visited >= 3000 || entries.length >= 400) { truncated = true; return; }
    const items = (await fs.readdir(dir, { withFileTypes: true })).sort((a,b) =>
      Number(b.isDirectory())-Number(a.isDirectory()) || a.name.localeCompare(b.name));
    for (const item of items) {
      if (++visited > 3000 || entries.length >= 400) { truncated = true; return; }
      if (item.name.startsWith('.') || item.isSymbolicLink() || skip.has(item.name)) continue;
      const abs = path.join(dir, item.name);
      if (item.isDirectory()) { try { await visit(abs, depth + 1); } catch { truncated = true; } }
      else if (item.isFile() && /\.dur$/i.test(item.name)) entries.push(path.relative(root, abs));
    }
  }
  await visit(root, 0);
  return { entries, truncated };
}
module.exports = { SAMPLE, validateText, execute, morphPreview, indexProject, load, runProjectTests, validateProjectTestReport, classifyProjectTestResult, executeTyped, classifyTypedResult, importChoice, readImportSnapshot, importTyped, IMPORT_IR_LIMIT, inspectTyped, validateInspectionOutput, inspectionExtension, saveInspectionOutput, inspectionSourceSpans, validateProjectInventory, runProjectInventory, validateProjectDoc, runProjectDoc, runProjectFormat, validateProjectFormat, previewProjectSource, createProjectLock, validProjectPin, validateProjectVerification, verifyProjectPinned, validatePackageRun, runPinnedPackage, PACKAGE_LIMIT, validShieldBudget, validateShieldSlots, validateShieldRun, runTypedShield, validateTypedTimeline, recordTypedTimeline, classifyTypedDiagnostic, diagnoseTyped };
