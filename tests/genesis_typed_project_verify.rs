#![forbid(unsafe_code)]
use durc::next::genesis_project::typed_command;
use sha2::{Digest,Sha256};
use std::{fs,path::PathBuf,sync::atomic::{AtomicU64,Ordering},process::Command};

static N:AtomicU64=AtomicU64::new(0);
struct Fixture(PathBuf);
impl Fixture {
    fn new(multi: bool, code: &[u8]) -> Self {
        let root=std::env::temp_dir().join(format!("genesis-verified-project-{}-{}",std::process::id(),N.fetch_add(1,Ordering::Relaxed)));
        fs::create_dir(&root).unwrap();
        let f=Self(root);
        fs::write(f.0.join("dur.project"),format!("DURPROJECT {}\nname verify-test\nversion 0.1.0\nprofile typed\nentry main.dur\n{}",if multi {3}else{2},if multi {"module util.dur\n"}else{""})).unwrap();
        fs::write(f.0.join("main.dur"),code).unwrap();
        if multi {fs::write(f.0.join("util.dur"),b"int helper(){return 42;}").unwrap();}
        f
    }
    fn cmd(&self,op:&str)->Result<String,String> {typed_command(&["project",op,self.0.to_str().unwrap()])}
    fn check(&self,op:&str,pin:&str,budget:&str)->Result<String,String> {
        typed_command(&["project",op,self.0.to_str().unwrap(),"--lock-sha256",pin,"--budget",budget])
    }
    fn pin(&self)->String {format!("{:x}",Sha256::digest(fs::read(self.0.join("dur.lock")).unwrap()))}
    fn build(&self)->String {self.cmd("lock").unwrap();self.cmd("build").unwrap();self.pin()}
    fn snapshot(&self)->Vec<(String,Vec<u8>)> {
        let mut files=fs::read_dir(&self.0).unwrap().map(|e|{let e=e.unwrap();(e.file_name().into_string().unwrap(),fs::read(e.path()).unwrap())}).collect::<Vec<_>>();
        files.sort();files
    }
}
impl Drop for Fixture {fn drop(&mut self){let _=fs::remove_dir_all(&self.0);}}

#[test]
fn positive_readonly_and_real_cli_execution() {
    for multi in [false,true] {
        let f=Fixture::new(multi,if multi {b"int main(){return helper();}"} else {b"int main(){return 42;}"});
        let pin=f.build();
        let snapshot=f.snapshot();
        let verified=f.check("verify",&pin,"100").unwrap();
        assert!(verified.contains("\"executed\":false"));
        assert!(!verified.contains("\"outcome\":"));
        assert!(verified.contains(&format!("\"lock_sha256\":\"{pin}\"")));
        assert!(verified.contains("\"artifact_verified\":true"));
        let output=Command::new(env!("CARGO_BIN_EXE_dur-genesis")).args(["typed","project","run-verified",f.0.to_str().unwrap(),"--lock-sha256",&pin,"--budget","100"]).output().unwrap();
        assert!(output.status.success(),"{:?}",output);
        let out=String::from_utf8(output.stdout.clone()).unwrap();
        assert!(out.contains("\"executed\":true"));
        assert!(out.contains("\"value\":{\"int\":\"42\"}"));
        let field=|key:&str| out.split_once(&format!("\"{key}\":")).unwrap().1.split([',','}']).next().unwrap().parse::<u64>().unwrap();
        assert!(field("fuel_used")<=field("max_fuel"));
        assert_eq!(output.stdout,f.check("run-verified",&pin,"100").unwrap().as_bytes());
        assert_eq!(f.snapshot(),snapshot);
    }
}
#[test]
fn external_pin_not_replaceable_by_regenerated_lock() {
    let f=Fixture::new(true,b"int main(){return helper();}");
    let trusted=f.build();
    fs::write(f.0.join("util.dur"),b"int helper(){return 43;}").unwrap();
    assert!(f.check("verify",&trusted,"100").unwrap_err().contains("lock mismatch"));
    fs::remove_file(f.0.join("dur.lock")).unwrap();
    fs::remove_file(f.0.join("project.durir")).unwrap();
    let new_pin=f.build();
    assert_ne!(trusted,new_pin);
    assert!(f.check("run-verified",&trusted,"100").unwrap_err().contains("pinned lock"));
    assert!(f.check("run-verified",&new_pin,"100").unwrap().contains("\"int\":\"43\""));
}
#[test]
fn artifact_missing_changed_or_oversized_refused() {
    let f=Fixture::new(false,b"int main(){return 42;}");
    let pin=f.build();
    let path=f.0.join("project.durir");
    let bytes=fs::read(&path).unwrap();
    fs::remove_file(&path).unwrap();
    assert!(f.check("run-verified",&pin,"100").is_err());
    let mut broken=bytes.clone();broken[0]=b'X';
    fs::write(&path,broken).unwrap();
    assert!(f.check("verify",&pin,"100").unwrap_err().contains("artifact differs"));
    fs::write(&path,vec![0;bytes.len()+1]).unwrap();
    assert!(f.check("run-verified",&pin,"100").is_err());
    fs::write(&path,bytes).unwrap();
    assert!(f.check("verify",&pin,"100").is_ok());
}
#[test]
fn budget_bound_and_trap_not_success_value() {
    let f=Fixture::new(false,b"int main(){return 1/0;}");
    let pin=f.build();
    for invalid in ["0","65537","00001","-1","+1","1 ","99999999999"] {
        assert!(f.check("verify",&pin,invalid).is_err());
    }
    assert!(f.check("run-verified",&pin,"1").unwrap_err().contains("exceeds budget"));
    let v=f.check("run-verified",&pin,"100").unwrap();
    assert!(v.contains("\"outcome\":\"trapped\""));assert!(v.contains("\"kind\":\"division_by_zero\""));
    assert!(!v.contains("\"value\":"));
    for invalid in ["", "AA", &"G".repeat(64), &"a".repeat(63), &"A".repeat(64)] {assert!(f.check("verify",invalid,"100").is_err());}
}
#[cfg(unix)]
#[test]
fn symlink_artifact_lock_and_root_refused() {
    use std::os::unix::fs::symlink;
    let f=Fixture::new(false,b"int main(){return 42;}");
    let pin=f.build();
    for name in ["project.durir","dur.lock"] {
        let p=f.0.join(name); let other=f.0.join(format!("{name}.old"));
        fs::rename(&p,&other).unwrap();symlink(&other,&p).unwrap();
        assert!(f.check("run-verified",&pin,"100").is_err());
        fs::remove_file(&p).unwrap();fs::rename(&other,&p).unwrap();
    }
    let alias=f.0.join("alias");
    symlink(&f.0,&alias).unwrap();
    assert!(typed_command(&["project","run-verified",alias.to_str().unwrap(),"--lock-sha256",&pin,"--budget","100"]).is_err());
}
