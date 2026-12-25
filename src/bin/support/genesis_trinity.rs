//! Finite differential execution of validated typed IR8 and emitted JavaScript.
//! The caller explicitly trusts the pinned Node executable and host dependencies.
use durc::next::{genesis_typed::{self, Module}, genesis_typed_morph, genesis_typed_vm::{self, Outcome, TrapKind, Value}};
use sha2::{Digest,Sha256};
use std::{
    fs, io::{Read,Write}, path::{Path,PathBuf}, process::{Command,Stdio},
    sync::{atomic::{AtomicU64,Ordering},mpsc}, thread,
    time::{Duration,Instant,SystemTime,UNIX_EPOCH},
};
const SOURCE_LIMIT:usize=65_536;
const IR_LIMIT:usize=262_144;
const VECTOR_LIMIT:usize=65_536;
const JS_LIMIT:usize=2*1024*1024;
const TOOL_LIMIT:u64=256*1024*1024;
const PIPE_LIMIT:u64=128*1024;
const ROW_LIMIT:usize=64;
const FUEL:u64=65_536;
static SEQ:AtomicU64=AtomicU64::new(0);
type R<T>=Result<T,&'static str>;

#[derive(Debug,Clone,PartialEq,Eq)]
enum Observed { Int(i64), Bool(bool), Trap(&'static str), Error(&'static str) }
impl Observed {
    fn json(&self)->String {
        match self {
            Self::Int(n)=>format!(r#"["i64","{n}"]"#),
            Self::Bool(b)=>format!(r#"["bool",{b}]"#),
            Self::Trap(k)=>format!(r#"["trap","{k}"]"#),
            Self::Error(k)=>format!(r#"["error","{k}"]"#),
        }
    }
}
#[derive(Debug)]
struct Row { name:String, args:Vec<Value> }
#[derive(Debug)]
struct Receipt {
    source:Option<String>, vectors:Option<String>, wire:Option<String>, node:Option<String>, js:Option<String>,
    total:usize, matched:usize, rows:Vec<(String,Observed,Observed)>, reason:Option<&'static str>,
}
impl Receipt {
    fn empty()->Self {Self{source:None,vectors:None,wire:None,node:None,js:None,total:0,matched:0,rows:Vec::new(),reason:None}}
    fn status(&self)->&'static str {
        if self.reason.is_some(){"UNSUPPORTED"}else if self.matched==self.total{"MATCHED_TESTS"}else{"FAILED"}
    }
    fn json(&self)->String {
        let hash=|x:&Option<String>|x.as_ref().map(|s|format!(r#""{s}""#)).unwrap_or_else(||"null".into());
        let row=|(i,(name,a,b)):(usize,&(String,Observed,Observed))|format!(r#"{{"index":{i},"function":"{name}","vm":{},"node":{}}}"#,a.json(),b.json());
        let observations=self.rows.iter().enumerate().map(row).collect::<Vec<_>>().join(",");
        let mismatches=self.rows.iter().enumerate().filter(|(_,(_,a,b))|a!=b).map(row).collect::<Vec<_>>().join(",");
        let reason=self.reason.map(|r|format!(r#""{r}""#)).unwrap_or_else(||"null".into());
        format!(r#"{{"profile":"genesis-trinity-native-js-v1","scope":"finite selected tests only; not mathematical equivalence or OS isolation","proof":false,"status":"{}","source_sha256":{},"vectors_sha256":{},"ir_sha256":{},"node_sha256":{},"javascript_sha256":{},"vector_count":{},"matched":{},"observations":[{observations}],"mismatches":[{mismatches}],"reason":{reason}}}"#,
            self.status(),hash(&self.source),hash(&self.vectors),hash(&self.wire),hash(&self.node),hash(&self.js),self.total,self.matched)+"\n"
    }
}

fn digest(bytes:&[u8])->String {format!("{:x}",Sha256::digest(bytes))}
fn is_pin(p:&str)->bool {p.len()==64&&p.bytes().all(|b|b.is_ascii_digit()||matches!(b,b'a'..=b'f'))}
fn read_regular(p:&Path,cap:usize)->R<Vec<u8>> {
    let m=fs::symlink_metadata(p).map_err(|_|"input not found")?;
    if !m.file_type().is_file()||m.len()==0||m.len()>cap as u64{return Err("nonregular or oversized input");}
    let f=fs::File::open(p).map_err(|_|"input open failed")?;
    let actual=f.metadata().map_err(|_|"input metadata failed")?;
    if !actual.is_file()||actual.len()!=m.len(){return Err("input changed");}
    let mut b=Vec::new();f.take((cap+1) as u64).read_to_end(&mut b).map_err(|_|"input read failed")?;
    if b.len() as u64!=m.len()||b.len()>cap{return Err("input changed or exceeds bound");}
    Ok(b)
}
fn parse_int(v:&str)->Option<i64>{let n=v.parse::<i64>().ok()?;if n.to_string()==v{Some(n)}else{None}}
fn parse_arg(v:&str)->R<Value>{match v {"true"=>Ok(Value::Bool(true)),"false"=>Ok(Value::Bool(false)),_=>parse_int(v).map(Value::Int).ok_or("noncanonical scalar argument")}}
fn name_ok(v:&str)->bool {
    !v.is_empty()&&v.len()<=128&&v.bytes().enumerate().all(|(i,b)|b.is_ascii_alphabetic()||b==b'_'||(i>0&&b.is_ascii_digit()))
}
fn vectors(raw:&[u8])->R<Vec<Row>> {
    let t=std::str::from_utf8(raw).map_err(|_|"invalid vectors UTF-8")?;
    let body=t.strip_prefix("DURVECTORS 1\n").and_then(|s|s.strip_suffix('\n')).ok_or("expected canonical DURVECTORS 1 framing")?;
    if !body.is_ascii(){return Err("non-ASCII vectors");}
    let mut rows=Vec::new();
    for line in body.split('\n') {
        if rows.len()==ROW_LIMIT{return Err("vector count limit");}
        let mut words=line.split(' ');
        let name=words.next().ok_or("missing vector name")?;
        if !name_ok(name){return Err("unsupported vector function identifier");}
        let args=words.map(parse_arg).collect::<R<Vec<_>>>()?;
        if args.len()>16{return Err("vector argument limit");}
        rows.push(Row{name:name.into(),args});
    }
    if rows.is_empty(){return Err("empty vectors");}
    Ok(rows)
}
fn vm(module:&Module,row:&Row)->R<Observed> {
    let run=genesis_typed_vm::execute(module,&row.name,&row.args,FUEL,0).map_err(|_|"invalid VM vector or admission")?;
    match run.outcome {
        Outcome::Value(Value::Int(n))=>Ok(Observed::Int(n)),Outcome::Value(Value::Bool(b))=>Ok(Observed::Bool(b)),
        Outcome::Trap(t)=>match t.kind {
            TrapKind::Overflow=>Ok(Observed::Trap("overflow")),
            TrapKind::DivisionByZero=>Ok(Observed::Trap("division_by_zero")),
            TrapKind::InvalidShift=>Ok(Observed::Trap("invalid_shift")),
            TrapKind::FuelExhausted=>Err("VM fuel exhausted"),
        }
    }
}
struct Scratch(PathBuf);
impl Drop for Scratch{fn drop(&mut self){let _=fs::remove_dir_all(&self.0);}}
fn scratch()->R<Scratch> {
    let stamp=SystemTime::now().duration_since(UNIX_EPOCH).map_err(|_|"clock error")?.as_nanos();
    for _ in 0..32 {
        let p=std::env::temp_dir().join(format!("dur-trinity-{}-{stamp}-{}",std::process::id(),SEQ.fetch_add(1,Ordering::Relaxed)));
        let b=fs::DirBuilder::new();
        #[cfg(unix)] let b={use std::os::unix::fs::DirBuilderExt;let mut b=b;b.mode(0o700);b};
        match b.create(&p){Ok(())=>return Ok(Scratch(p)),Err(e) if e.kind()==std::io::ErrorKind::AlreadyExists=>{},Err(_)=>return Err("scratch creation failed")}
    }
    Err("scratch allocation limit")
}
fn stage_node(path:&Path,pin:&str,dest:&Path)->R<()> {
    if !path.is_absolute()||!is_pin(pin){return Err("absolute Node path and exact lowercase SHA256 required");}
    let source=path.canonicalize().map_err(|_|"Node executable not found")?;
    let meta=fs::symlink_metadata(&source).map_err(|_|"Node metadata failed")?;
    if !meta.file_type().is_file()||meta.len()==0||meta.len()>TOOL_LIMIT{return Err("bounded regular Node executable required");}
    let mut f=fs::File::open(source).map_err(|_|"Node open failed")?;
    let mut out=fs::OpenOptions::new().create_new(true).write(true).open(dest).map_err(|_|"Node snapshot creation failed")?;
    let mut h=Sha256::new();let mut size=0u64;let mut buf=[0u8;65536];
    loop{
        let n=f.read(&mut buf).map_err(|_|"Node snapshot read failed")?;if n==0{break;}
        size=size.checked_add(n as u64).ok_or("Node size overflow")?;if size>TOOL_LIMIT{return Err("Node size limit");}
        h.update(&buf[..n]);out.write_all(&buf[..n]).map_err(|_|"Node snapshot write failed")?;
    }
    if size!=meta.len()||format!("{:x}",h.finalize())!=pin{return Err("Node SHA256 mismatch");}
    drop(out);
    #[cfg(unix)]{use std::os::unix::fs::PermissionsExt;fs::set_permissions(dest,fs::Permissions::from_mode(0o500)).map_err(|_|"Node snapshot mode failed")?;}
    Ok(())
}
const DRIVER:&str=r#"import * as d from './module.mjs';
import fs from 'node:fs';
for(const row of JSON.parse(fs.readFileSync('./vectors.json','utf8'))){
 const name='dur_fn_'+row.function.replace(/_/g,'_5f');
 try {
  const fn=d[name]; if(typeof fn!=='function') throw Error('missing export');
  const args=row.args.map(v=>typeof v==='string'?BigInt(v):v);
  const x=fn(...args);
  if(typeof x==='bigint') console.log('i64 '+x.toString());
  else if(typeof x==='boolean') console.log('bool '+x.toString());
  else console.log('error unexpected_return_type');
 }catch(e){
  if(e instanceof d.DurTrap && ['overflow','division_by_zero','invalid_shift'].includes(e.kind)) console.log('trap '+e.kind);
  else console.log('error '+(e?.name==='TypeError'?'TypeError':e?.name==='RangeError'?'RangeError':'unexpected_exception'));
 }
}
"#;
fn vector_json(rows:&[Row])->String {
    format!("[{}]",rows.iter().map(|r|{
        let args=r.args.iter().map(|v|match v{Value::Int(n)=>format!(r#""{n}""#),Value::Bool(b)=>b.to_string()}).collect::<Vec<_>>().join(",");
        format!(r#"{{"function":"{}","args":[{args}]}}"#,r.name)
    }).collect::<Vec<_>>().join(","))
}
fn pipe<Rd:Read+Send+'static>(reader:Rd)->mpsc::Receiver<std::io::Result<Vec<u8>>>{
    let (tx,rx)=mpsc::sync_channel(1);
    thread::spawn(move||{let mut b=Vec::new();let result=reader.take(PIPE_LIMIT+1).read_to_end(&mut b).map(|_|b);let _=tx.send(result);});rx
}
fn node_output(exe:&Path,root:&Path)->R<Vec<u8>>{node_output_with_deadline(exe,root,Duration::from_secs(10))}
fn node_output_with_deadline(exe:&Path,root:&Path,deadline:Duration)->R<Vec<u8>>{
    let mut child=Command::new(exe).arg("driver.mjs").current_dir(root).env_clear().env("LANG","C").env("LC_ALL","C").env("HOME",root)
      .stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().map_err(|_|"Node launch failed")?;
    let stdout=pipe(child.stdout.take().ok_or("Node stdout unavailable")?);
    let stderr=pipe(child.stderr.take().ok_or("Node stderr unavailable")?);
    let start=Instant::now();
    let status=loop{
        match child.try_wait(){
            Ok(Some(s))=>break s,
            Ok(None) if start.elapsed()<deadline=>thread::sleep(Duration::from_millis(10)),
            _=>{let _=child.kill();let _=child.wait();return Err("Node process deadline or failure");}
        }
    };
    let get=|rx:mpsc::Receiver<std::io::Result<Vec<u8>>>|rx.recv_timeout(Duration::from_secs(2)).map_err(|_|"Node pipe deadline")?.map_err(|_|"Node pipe read failed");
    let out=get(stdout)?;let err=get(stderr)?;
    if out.len() as u64>PIPE_LIMIT||err.len() as u64>PIPE_LIMIT{return Err("Node pipe output limit");}
    if !status.success()||!err.is_empty(){return Err("Node runtime failed");}
    Ok(out)
}
fn parse_node(data:&[u8],expected:usize)->R<Vec<Observed>>{
    let text=std::str::from_utf8(data).map_err(|_|"Node output UTF-8")?.strip_suffix('\n').ok_or("Node output framing")?;
    let out=text.split('\n').map(|line|{
        if let Some(n)=line.strip_prefix("i64 "){return Ok(parse_int(n).map(Observed::Int).unwrap_or(Observed::Error("invalid_result_schema")));}
        match line {
            "bool true"=>Ok(Observed::Bool(true)),"bool false"=>Ok(Observed::Bool(false)),
            "trap overflow"=>Ok(Observed::Trap("overflow")),"trap division_by_zero"=>Ok(Observed::Trap("division_by_zero")),"trap invalid_shift"=>Ok(Observed::Trap("invalid_shift")),
            "error TypeError"=>Ok(Observed::Error("TypeError")),"error RangeError"=>Ok(Observed::Error("RangeError")),
            "error unexpected_return_type"=>Ok(Observed::Error("unexpected_return_type")),"error unexpected_exception"=>Ok(Observed::Error("unexpected_exception")),
            _=>Ok(Observed::Error("invalid_result_schema"))
        }
    }).collect::<R<Vec<_>>>()?;
    if out.len()!=expected{return Err("Node result row count mismatch");}
    Ok(out)
}
fn run_inner(input:&Path,vector_file:&Path,node:&Path,pin:&str,report:&mut Receipt,transform:impl FnOnce(String)->String)->R<()>{
    if !cfg!(unix){return Err("Unix host required for native Trinity");}
    let ext=input.extension().and_then(|e|e.to_str()).ok_or("expected .dur or .durir")?;
    let cap=match ext{"dur"=>SOURCE_LIMIT,"durir"=>IR_LIMIT,_=>return Err("expected .dur or .durir")};
    let raw=read_regular(input,cap)?;report.source=Some(digest(&raw));
    let raw_vectors=read_regular(vector_file,VECTOR_LIMIT)?;report.vectors=Some(digest(&raw_vectors));
    let rows=vectors(&raw_vectors)?;report.total=rows.len();
    let text=std::str::from_utf8(&raw).map_err(|_|"invalid source UTF-8")?;
    let module=if ext=="dur"{genesis_typed::lower(text)}else{genesis_typed::decode(text)}.map_err(|_|"invalid typed input")?;
    let wire=module.encode();if ext=="durir"&&wire.as_bytes()!=raw{return Err("noncanonical typed IR input");}
    report.wire=Some(digest(wire.as_bytes()));
    let expected=rows.iter().map(|r|vm(&module,r)).collect::<R<Vec<_>>>()?;
    let js=transform(genesis_typed_morph::emit(&module,"javascript").map_err(|_|"JavaScript emission failed")?);
    if js.len()>JS_LIMIT{return Err("JavaScript output limit");}
    report.js=Some(digest(js.as_bytes()));
    let scratch=scratch()?;
    let root=scratch.0.canonicalize().map_err(|_|"scratch path failed")?;
    let exe=root.join("node");
    stage_node(node,pin,&exe)?;report.node=Some(pin.into());
    for (name,data) in [("module.mjs",js.as_bytes()),("driver.mjs",DRIVER.as_bytes()),("vectors.json",vector_json(&rows).as_bytes())] {
        let mut file=fs::OpenOptions::new().create_new(true).write(true).open(root.join(name)).map_err(|_|"scratch file creation failed")?;
        file.write_all(data).map_err(|_|"scratch file write failed")?;
    }
    let actual=parse_node(&node_output(&exe,&root)?,rows.len())?;
    for ((row,a),b) in rows.into_iter().zip(expected).zip(actual){
        if a==b{report.matched+=1;}
        report.rows.push((row.name,a,b));
    }
    Ok(())
}
fn qualify(input:&Path,vector_file:&Path,node:&Path,pin:&str,transform:impl FnOnce(String)->String)->Receipt{
    let mut report=Receipt::empty();
    if let Err(e)=run_inner(input,vector_file,node,pin,&mut report,transform){report.reason=Some(e);}
    report
}
pub(super) fn command(input:&str,vector_file:&str,node:&str,pin:&str)->(String,i32){
    let r=qualify(Path::new(input),Path::new(vector_file),Path::new(node),pin,|js|js);
    let code=match r.status(){"MATCHED_TESTS"=>0,"FAILED"=>1,_=>2};
    (r.json(),code)
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]fn vectors_are_canonical(){
        assert_eq!(vectors(b"DURVECTORS 1\nfoo_bar -9223372036854775808 true\nmain\n").unwrap().len(),2);
        for bad in [b"DURVECTORS 1\nmain -0\n".as_slice(),b"DURVECTORS 1\nmain +1\n",b"DURVECTORS 1\nmain  1\n",b"DURVECTORS 1\nmain 9223372036854775808\n",b"DURVECTORS 1\nmain",b"DURVECTORS 1\n\n"]{assert!(vectors(bad).is_err());}
        assert!(vectors(format!("DURVECTORS 1\n{}","main\n".repeat(65)).as_bytes()).is_err());
    }
    #[test]fn node_results_are_typed(){
        assert_eq!(parse_node(b"i64 1\nbool true\ntrap overflow\n",3).unwrap(),vec![Observed::Int(1),Observed::Bool(true),Observed::Trap("overflow")]);
        assert_eq!(parse_node(b"i64 +1\n",1).unwrap(),vec![Observed::Error("invalid_result_schema")]);
        assert!(parse_node(b"i64 1\n",2).is_err());
    }
    #[cfg(unix)]
    #[test]fn synthetic_child_limits_fail_closed(){
        use std::os::unix::fs::PermissionsExt;
        let s=scratch().unwrap();let script=s.0.join("child");
        let run=|text:&str,deadline:Duration|{
            if script.exists(){fs::set_permissions(&script,fs::Permissions::from_mode(0o700)).unwrap();}
            fs::write(&script,text).unwrap();fs::set_permissions(&script,fs::Permissions::from_mode(0o500)).unwrap();
            node_output_with_deadline(&script,&s.0,deadline)
        };
        assert_eq!(run("#!/bin/sh\nexec /bin/sleep 3\n",Duration::from_millis(100)).unwrap_err(),"Node process deadline or failure");
        // Shell builtin output generates >128 KiB without using inherited PATH.
        assert_eq!(run("#!/bin/sh\nx=0; while [ \"$x\" -lt 20000 ]; do printf '%s' 'abcdefghij'; x=$((x+1)); done\n",Duration::from_secs(4)).unwrap_err(),"Node pipe output limit");
        // Direct child exits; a short-lived descendant retains inherited output.
        assert_eq!(run("#!/bin/sh\n/bin/sleep 3 &\nexit 0\n",Duration::from_secs(4)).unwrap_err(),"Node pipe deadline");
    }
    #[test]
    #[ignore="requires explicit trusted local Node and its SHA256"]
    fn actual_node_mutation_control(){
        let node=PathBuf::from(std::env::var("DUR_TRINITY_TEST_NODE").expect("node path"));
        let pin=std::env::var("DUR_TRINITY_TEST_NODE_SHA256").expect("node SHA256");
        let s=scratch().unwrap();let src=s.0.join("source.dur");let vec=s.0.join("vectors");
        fs::write(&src,"int foo_bar(int a,int b){return a^b;}int main(){return 42;}").unwrap();
        fs::write(&vec,"DURVECTORS 1\nfoo_bar 1 1\nfoo_bar 2 1\nmain\n").unwrap();
        let good=qualify(&src,&vec,&node,&pin,|x|x);assert_eq!(good.status(),"MATCHED_TESTS");assert_eq!(good.matched,3);
        let mutant=qualify(&src,&vec,&node,&pin,|x|{let old="const t2 = (dur_arg_a) ^ (dur_arg_b);";assert_eq!(x.matches(old).count(),1);x.replacen(old,"const t2 = (dur_arg_a) | (dur_arg_b);",1)});
        assert_eq!(mutant.status(),"FAILED");assert_eq!(mutant.matched,2);assert_eq!(mutant.rows[0],("foo_bar".into(),Observed::Int(0),Observed::Int(1)));
    }
}
