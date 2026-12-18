#![forbid(unsafe_code)]
use std::{env,fs,io::Read};
fn read(path:&str,limit:u64)->Result<Vec<u8>,Box<dyn std::error::Error>>{
    let mut b=Vec::new();fs::File::open(path)?.take(limit+1).read_to_end(&mut b)?;
    if b.len() as u64>limit{return Err("file too large".into());}Ok(b)
}
fn run()->Result<(),Box<dyn std::error::Error>>{
    let args:Vec<String>=env::args().skip(1).collect();
    match args.as_slice(){
        [cmd] if cmd=="--version"=>println!("DUR {}",env!("CARGO_PKG_VERSION")),
        [cmd,input] if cmd=="check"=>{durc::compile(std::str::from_utf8(&read(input,65536)?)?)?;println!("OK");}
        [cmd,input,output] if cmd=="build"=>{let b=durc::bytecode::build(std::str::from_utf8(&read(input,65536)?)?)?;use std::io::Write;fs::OpenOptions::new().write(true).create_new(true).open(output)?.write_all(&b)?;}
        [cmd,input] if cmd=="run"=>{println!("{}",durc::bytecode::execute(&read(input,100000)?)?);}
        _=>return Err("usage: dur check FILE.dur | dur build FILE.dur FILE.durb | dur run FILE.durb | dur --version".into())
    }Ok(())
}
fn main(){if let Err(e)=run(){eprintln!("DUR: {e}");std::process::exit(1);}}
