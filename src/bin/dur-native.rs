#![forbid(unsafe_code)]
use std::{fs,io::{Read,Write},process::Command};
use durc::ast::Expr;
fn run()->Result<(),Box<dyn std::error::Error>>{
 let args:Vec<_>=std::env::args_os().skip(1).collect();
 if args.len()!=2{return Err("usage: dur-native INPUT.dur NEW_OUTPUT_DIRECTORY".into());}
 let mut source=String::new();
 fs::File::open(&args[0])?.take(65537).read_to_string(&mut source)?;
 let p=durc::compile(&source)?;
 let mut code=String::from("fn main(){\n");
 let mut names=std::collections::BTreeMap::new();
 for (i,n) in p.nodes.iter().enumerate(){
 let expr=match &n.expr{
 Expr::Call(..)=>return Err("helper calls require transaction source".into()),
 Expr::Int(v)=>format!("{v}i64"),
 Expr::Name(s)=>format!("v{}",names.get(s).ok_or("unknown name")?),
 Expr::Neg(a)=>format!("v{a}.checked_neg().expect(\"DUR arithmetic trap\")"),
 Expr::Binary(op,a,b)=>{
 let method=match op{b'+'=>"checked_add",b'-'=>"checked_sub",b'*'=>"checked_mul",b'/'=>"checked_div",b'%'=>"checked_rem",_=>return Err("invalid operator".into())};
 format!("v{a}.{method}(v{b}).expect(\"DUR arithmetic trap\")")
 }};
 code.push_str(&format!("let v{i}:i64={expr};\n"));
 for l in p.locals.iter().filter(|l|l.value==i){names.insert(l.name.clone(),i);}
 }
 code.push_str(&format!("println!(\"{{}}\",v{});\n}}\n",p.result));
 let dir=std::path::PathBuf::from(&args[1]);
 fs::create_dir(&dir)?;
 let src=dir.join("generated.rs");
 fs::OpenOptions::new().create_new(true).write(true).open(&src)?.write_all(code.as_bytes())?;
 let exe=dir.join(if cfg!(windows){"program.exe"}else{"program"});
 let status=Command::new("rustc").arg("--edition=2021").arg("-C").arg("opt-level=2").arg("-C").arg("panic=abort").arg(&src).arg("-o").arg(&exe).status()?;
 if !status.success(){return Err("native backend failed".into());}
 println!("{}",exe.display());Ok(())
}
fn main(){if let Err(e)=run(){eprintln!("DUR: {e}");std::process::exit(1);}}
