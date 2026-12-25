#![forbid(unsafe_code)]
use durc::next::genesis_project::typed_command;
use sha2::{Digest,Sha256};
use std::{fs,path::{Path,PathBuf},sync::atomic::{AtomicU64,Ordering},process::Command};

static N:AtomicU64=AtomicU64::new(0);
struct Fixture(PathBuf);
fn sha(bytes:&[u8])->String {format!("{:x}",Sha256::digest(bytes))}
impl Fixture {
    fn new(multi:bool)->Self {
        let root=std::env::temp_dir().join(format!("genesis-typed-package-{}-{}",std::process::id(),N.fetch_add(1,Ordering::Relaxed)));
        fs::create_dir(&root).unwrap();
        let f=Self(root);
        fs::write(f.0.join("dur.project"),format!("DURPROJECT {}\nname verify-test\nversion 0.1.0\nprofile typed\nentry main.dur\n{}",if multi {3}else{2},if multi {"module util.dur\n"}else{""})).unwrap();
        fs::write(f.0.join("main.dur"),if multi {b"int main(){return helper();}".as_slice()}else{b"int main(){return 42;}" }).unwrap();
        if multi {fs::write(f.0.join("util.dur"),b"int helper(){return 42;}").unwrap();}
        f
    }
    fn cmd(&self,op:&str)->Result<String,String> {typed_command(&["project",op,self.0.to_str().unwrap()])}
    fn build(&self)->String {self.cmd("lock").unwrap();self.cmd("build").unwrap();sha(&fs::read(self.0.join("dur.lock")).unwrap())}
    fn pack(&self,pin:&str,budget:&str)->Result<String,String> {typed_command(&["project","pack",self.0.to_str().unwrap(),"--lock-sha256",pin,"--budget",budget])}
    fn path(&self)->PathBuf{self.0.join("project.durpkg")}
    fn verify(&self,pin:&str,budget:&str)->Result<String,String> {typed_command(&["package","verify",self.path().to_str().unwrap(),"--sha256",pin,"--budget",budget])}
    fn import(&self,pin:&str,budget:&str,into:&Path)->Result<String,String> {typed_command(&["package","import",self.path().to_str().unwrap(),"--sha256",pin,"--budget",budget,"--into",into.to_str().unwrap()])}
}
impl Drop for Fixture {fn drop(&mut self){let _=fs::remove_dir_all(&self.0);}}

fn field_ranges(bytes:&[u8])->Vec<std::ops::Range<usize>> {
    assert!(bytes.starts_with(b"DURPKG 1\n"));
    let mut i=9;let mut result=Vec::new();
    while i<bytes.len(){
        let n=u32::from_be_bytes(bytes[i..i+4].try_into().unwrap()) as usize;i+=4;
        result.push(i..i+n);i+=n;
    }
    assert_eq!(i,bytes.len());result
}
#[test]
fn reproducible_v2_v3_cross_copy_and_actual_cli_run() {
    for multi in [false,true] {
        let f=Fixture::new(multi);
        let lock=f.build();
        let out=f.pack(&lock,"100").unwrap();
        let pkg=fs::read(f.path()).unwrap();
        let pin=sha(&pkg);
        assert!(out.contains(&pin));
        assert!(f.pack(&lock,"100").is_err());
        let next=Fixture::new(multi);
        assert_eq!(next.build(),lock);
        next.pack(&lock,"100").unwrap();
        assert_eq!(fs::read(next.path()).unwrap(),pkg);
        assert!(f.verify(&pin,"100").unwrap().contains("\"executed\":false"));
        let dest=f.0.join("install");
        fs::create_dir(&dest).unwrap();
        let exe=env!("CARGO_BIN_EXE_dur-genesis");
        let o=Command::new(exe).args(["typed","package","import",f.path().to_str().unwrap(),"--sha256",&pin,"--budget","100","--into",dest.to_str().unwrap()]).output().unwrap();
        assert!(o.status.success(),"{:?}",o);
        assert_eq!(fs::read(dest.join("project.durir")).unwrap(),fs::read(f.0.join("project.durir")).unwrap());
        assert_eq!(fs::read_dir(&dest).unwrap().count(),1);
        assert!(f.import(&pin,"100",&dest).is_err());
        let run=Command::new(exe).arg("typed").arg("run").arg(dest.join("project.durir")).output().unwrap();
        assert!(run.status.success());assert!(String::from_utf8_lossy(&run.stdout).contains("\"int\":\"42\""));
    }
}
#[test]
fn source_lock_ir_never_trusted_even_with_recomputed_package_pin(){
    let f=Fixture::new(true);let lock=f.build();f.pack(&lock,"100").unwrap();
    let pkg=fs::read(f.path()).unwrap();let pin=sha(&pkg);let fields=field_ranges(&pkg);
    assert_eq!(fields.len(),5);
    // Recomputed pin cannot bypass malformed internal source/lock/IR.
    for field in [0,1,2,3,4] {
        let mut tampered=pkg.clone();let r=fields[field].clone();
        tampered[r.start]=b'X';
        fs::write(f.path(),&tampered).unwrap();
        assert!(f.verify(&pin,"100").is_err());
        assert!(f.verify(&sha(&tampered),"100").is_err());
    }
    // A valid source with a changed value is also rejected by embedded lock.
    let mut changed=pkg.clone();let range=fields[2].clone();
    let i=changed[range.clone()].windows(2).position(|x|x==b"42").unwrap()+range.start;
    changed[i+1]=b'3';fs::write(f.path(),&changed).unwrap();
    assert!(f.verify(&sha(&changed),"100").unwrap_err().contains("lock mismatch"));
}
#[test]
fn malformed_framing_sizes_and_budget_refuse() {
    let f=Fixture::new(false);let lock=f.build();
    assert!(f.pack(&lock,"1").is_err());assert!(!f.path().exists());f.pack(&lock,"100").unwrap();
    let pkg=fs::read(f.path()).unwrap();let pin=sha(&pkg);
    for b in ["0","1","65537","+100","00100"]{assert!(f.verify(&pin,b).is_err());}
    for size in [0,1,8,9,10,12,pkg.len()-1] {
        let bytes=&pkg[..size];fs::write(f.path(),bytes).unwrap();assert!(f.verify(&sha(bytes),"100").is_err());
    }
    let mut oversized=pkg.clone();oversized[9..13].copy_from_slice(&u32::MAX.to_be_bytes());
    fs::write(f.path(),&oversized).unwrap();assert!(f.verify(&sha(&oversized),"100").is_err());
    let mut trailing=pkg.clone();trailing.push(0);fs::write(f.path(),&trailing).unwrap();
    assert!(f.verify(&sha(&trailing),"100").unwrap_err().contains("trailing bytes"));
    let massive=vec![0;400_000];fs::write(f.path(),&massive).unwrap();assert!(f.verify(&sha(&massive),"100").is_err());
}
#[test]
fn pack_requires_trusted_built_snapshot_and_import_does_not_clobber() {
    let f=Fixture::new(false);let lock=f.build();
    assert!(f.pack(&"a".repeat(64),"100").is_err());
    let artifact=f.0.join("project.durir");
    let bytes=fs::read(&artifact).unwrap();
    fs::remove_file(&artifact).unwrap();assert!(f.pack(&lock,"100").is_err());
    fs::write(&artifact,b"malformed").unwrap();assert!(f.pack(&lock,"100").is_err());assert!(!f.path().exists());
    fs::write(&artifact,&bytes).unwrap();f.pack(&lock,"100").unwrap();
    let pin=sha(&fs::read(f.path()).unwrap());
    let dest=f.0.join("dest");fs::create_dir(&dest).unwrap();fs::write(dest.join("project.durir"),b"keep").unwrap();
    assert!(f.import(&pin,"100",&dest).is_err());assert_eq!(fs::read(dest.join("project.durir")).unwrap(),b"keep");
}
#[cfg(unix)]
#[test]
fn symlink_input_and_destination_refusal(){
    use std::os::unix::fs::symlink;
    let f=Fixture::new(false);let lock=f.build();
    f.pack(&lock,"100").unwrap();let pin=sha(&fs::read(f.path()).unwrap());
    let real=f.0.join("real.durpkg");fs::rename(f.path(),&real).unwrap();symlink(&real,f.path()).unwrap();
    assert!(f.verify(&pin,"100").is_err());fs::remove_file(f.path()).unwrap();fs::rename(&real,f.path()).unwrap();
    let target=f.0.join("target");fs::create_dir(&target).unwrap();
    let link=f.0.join("link");symlink(&target,&link).unwrap();
    assert!(f.import(&pin,"100",&link).is_err());assert_eq!(fs::read_dir(&target).unwrap().count(),0);
    let protected=f.0.join("protected");fs::write(&protected,b"keep").unwrap();
    symlink(&protected,target.join("project.durir")).unwrap();
    assert!(f.import(&pin,"100",&target).is_err());assert_eq!(fs::read(&protected).unwrap(),b"keep");
}

#[test]
fn pinned_direct_package_execution_cli_outcome_and_refusals() {
    fn snapshot(root: &Path) -> Vec<(PathBuf, Vec<u8>)> {
        let mut files = fs::read_dir(root).unwrap().map(|e| {
            let path = e.unwrap().path();
            (path.clone(), fs::read(path).unwrap())
        }).collect::<Vec<_>>();
        files.sort();
        files
    }
    for multi in [false, true] {
        let f = Fixture::new(multi);
        let lock = f.build();
        f.pack(&lock, "100").unwrap();
        let package = fs::read(f.path()).unwrap();
        let pin = sha(&package);
        let before = snapshot(&f.0);
        for binary in [env!("CARGO_BIN_EXE_dur-genesis"),env!("CARGO_BIN_EXE_dur")] {
            let call = |pin: &str, budget: &str| Command::new(binary)
                .args(["typed","package","run-verified",f.path().to_str().unwrap(),"--sha256",pin,"--budget",budget])
                .output().unwrap();
            let result = call(&pin, "100");
            assert!(result.status.success(), "{result:?}");
            let json = String::from_utf8(result.stdout).unwrap();
            for expected in [r#""profile":"genesis-typed-package-run-v1""#,r#""outcome":"returned""#,r#""int":"42""#,r#""signature_verified":false"#,r#""executed":true"#] {
                assert!(json.contains(expected), "{json}");
            }
            assert!(json.contains(&pin));
            assert!(json.contains(&lock));
            for (p,b) in [("invalid","100"),(&"0".repeat(64),"100"),(&pin,"1"),(&pin,"0"),(&pin,"65537")] {
                let refused = call(p,b);
                assert!(!refused.status.success() && refused.stdout.is_empty(), "{refused:?}");
            }
            assert_eq!(snapshot(&f.0), before);
        }
        let mut altered = package;
        altered.push(0);
        fs::write(f.path(), &altered).unwrap();
        let before = snapshot(&f.0);
        let result=Command::new(env!("CARGO_BIN_EXE_dur-genesis")).args(["typed","package","run-verified",f.path().to_str().unwrap(),"--sha256",&sha(&altered),"--budget","100"]).output().unwrap();
        assert!(!result.status.success() && result.stdout.is_empty());
        assert_eq!(snapshot(&f.0),before);
    }
    let f=Fixture::new(false);
    fs::write(f.0.join("main.dur"),b"int main(){return 1 / 0;}").unwrap();
    let lock=f.build();
    f.pack(&lock,"100").unwrap();
    let pin=sha(&fs::read(f.path()).unwrap());
    let before=snapshot(&f.0);
    let result=Command::new(env!("CARGO_BIN_EXE_dur-genesis")).args(["typed","package","run-verified",f.path().to_str().unwrap(),"--sha256",&pin,"--budget","100"]).output().unwrap();
    assert!(result.status.success(),"{result:?}");
    let out=String::from_utf8(result.stdout).unwrap();
    assert!(out.contains(r#""outcome":"trapped""#) && out.contains(r#""kind":"division_by_zero""#));
    assert!(!out.contains(r#""value":"#));
    assert_eq!(snapshot(&f.0),before);
}

#[test]
fn pinned_project_and_package_enforce_logical_slot_budget_without_writes() {
    let f=Fixture::new(true);
    fs::write(f.0.join("main.dur"),b"int main(){return helper(12);}").unwrap();
    fs::write(f.0.join("util.dur"),b"int leaf(int a,int b){int x=a+b;return x*2;} int helper(int a){int saved=a+1;return saved+leaf(saved,2);}").unwrap();
    let lock=f.build();f.pack(&lock,"100").unwrap();
    let pin=sha(&fs::read(f.path()).unwrap());
    let snapshot=||{let mut files=fs::read_dir(&f.0).unwrap().map(|e|{let p=e.unwrap().path();(p.clone(),fs::read(p).unwrap())}).collect::<Vec<_>>();files.sort();files};
    let before=snapshot();
    let package_path=f.path();
    for (kind,path,key,hash) in [("project",f.0.to_str().unwrap(),"--lock-sha256",&lock),("package",package_path.to_str().unwrap(),"--sha256",&pin)] {
        let verify=typed_command(&[kind,"verify",path,key,hash,"--budget","100","--slot-budget","8"]).unwrap();
        assert!(verify.contains("\"max_live_scalar_slots\":8") && verify.contains("\"executed\":false"),"{verify}");
        assert!(!verify.contains("peak_live_scalar_slots"));
        let run=typed_command(&[kind,"run-verified",path,key,hash,"--budget","100","--slot-budget","8"]).unwrap();
        assert!(run.contains("\"peak_live_scalar_slots\":8") && run.contains("\"executed\":true") && run.contains("43"),"{run}");
        let old=typed_command(&[kind,"run-verified",path,key,hash,"--budget","100"]).unwrap();
        assert!(!old.contains("slot_budget"));
        assert_eq!(run.replace(",\"slot_budget\":8,\"max_live_scalar_slots\":8,\"peak_live_scalar_slots\":8",""),old);
        for op in ["verify","run-verified"] {
            for cap in ["0","7","-1","+8","184467440737095516160"] {
                assert!(typed_command(&[kind,op,path,key,hash,"--budget","100","--slot-budget",cap]).is_err());
            }
            assert!(typed_command(&[kind,op,path,key,&"0".repeat(64),"--budget","100","--slot-budget","8"]).is_err());
            assert!(typed_command(&[kind,op,path,key,hash,"--budget","1","--slot-budget","8"]).is_err());
        }
        for executable in [env!("CARGO_BIN_EXE_dur-genesis"),env!("CARGO_BIN_EXE_dur")] {
            let good=Command::new(executable).args(["typed",kind,"run-verified",path,key,hash,"--budget","100","--slot-budget","8"]).output().unwrap();
            assert!(good.status.success(),"{}",String::from_utf8_lossy(&good.stderr));
            assert_eq!(String::from_utf8(good.stdout).unwrap(),run);
            let bad=Command::new(executable).args(["typed",kind,"run-verified",path,key,hash,"--budget","100","--slot-budget","7"]).output().unwrap();
            assert!(!bad.status.success() && bad.stdout.is_empty());
            assert!(String::from_utf8_lossy(&bad.stderr).contains("static live scalar slot bound"));
        }
        assert_eq!(snapshot(),before);
    }
}

#[test]
fn local_registry_admits_and_resolves_only_pinned_bytes() {
    for multi in [false,true] {
        let f=Fixture::new(multi);
        let lock=f.build();
        f.pack(&lock,"100").unwrap();
        let package=fs::read(f.path()).unwrap();
        let pin=sha(&package);
        let registry=f.0.join("registry");
        fs::create_dir(&registry).unwrap();
        let reg=registry.to_str().unwrap();
        let file=f.path();
        let file=file.to_str().unwrap();
        let stored=registry.join(format!("{pin}.durpkg"));
        for binary in [env!("CARGO_BIN_EXE_dur-genesis"),env!("CARGO_BIN_EXE_dur")] {
            let publish = |pin:&str,budget:&str,slots:&str| Command::new(binary).args(["typed","registry","publish",reg,file,"--sha256",pin,"--budget",budget,"--slot-budget",slots]).output().unwrap();
            let access = |op:&str,pin:&str,budget:&str,slots:&str| Command::new(binary).args(["typed","registry",op,reg,"--sha256",pin,"--budget",budget,"--slot-budget",slots]).output().unwrap();
            assert!(publish("../escape","100","100").status.code().unwrap()!=0);
            assert!(!publish(&pin.to_uppercase(),"100","100").status.success());
            assert!(!publish(&"0".repeat(64),"100","100").status.success());
            assert!(!publish(&pin,"1","100").status.success());
            assert!(!publish(&pin,"100","0").status.success());
            let expected_existing=stored.exists();
            let good=publish(&pin,"100","100");
            assert_eq!(good.status.success(),!expected_existing,"{good:?}");
            if !expected_existing {
                assert!(String::from_utf8_lossy(&good.stdout).contains(r#""action":"registry-published""#));
            }
            assert_eq!(fs::read(&stored).unwrap(),package);
            assert!(!publish(&pin,"100","100").status.success());
            for op in ["verify","run-verified"] {
                let found=access(op,&pin,"100","100");
                assert!(found.status.success(),"{found:?}");
                let direct=Command::new(binary).args(["typed","package",op,file,"--sha256",&pin,"--budget","100","--slot-budget","100"]).output().unwrap();
                assert!(direct.status.success());
                assert_eq!(direct.stdout,found.stdout);
                for (p,b,s) in [("../escape","100","100"),(&pin,"1","100"),(&pin,"100","0"),(&"1".repeat(64),"100","100")] {
                    assert!(!access(op,p,b,s).status.success());
                }
            }
            assert_eq!(fs::read_dir(&registry).unwrap().count(),1);
        }
        // Root remains read-only in verify/run path; corrupted same-name
        // bytes and repinned malformed packages must not be accepted.
        fs::write(&stored,b"corrupt").unwrap();
        let out=typed_command(&["registry","run-verified",reg,"--sha256",&pin,"--budget","100"]);
        assert!(out.is_err());
        assert_eq!(fs::read(&stored).unwrap(),b"corrupt");
        assert!(typed_command(&["registry","publish",reg,file,"--sha256",&pin,"--budget","100"]).is_err());
        assert_eq!(fs::read(&stored).unwrap(),b"corrupt");
        let bad=f.0.join("bad.durpkg");let mut bad_bytes=package.clone();bad_bytes.push(0);
        fs::write(&bad,&bad_bytes).unwrap();
        let bad_pin=sha(&bad_bytes);
        assert!(typed_command(&["registry","publish",reg,bad.to_str().unwrap(),"--sha256",&bad_pin,"--budget","100"]).is_err());
        assert!(!registry.join(format!("{bad_pin}.durpkg")).exists());
        assert_eq!(fs::read_dir(&registry).unwrap().count(),1);
        assert_eq!(fs::read(f.path()).unwrap(),package);
    }
}
#[cfg(unix)]
#[test]
fn registry_refuses_symlinks_and_preserves_destinations() {
    use std::os::unix::fs::symlink;
    let f=Fixture::new(false);let lock=f.build();f.pack(&lock,"100").unwrap();
    let pkg=fs::read(f.path()).unwrap();let pin=sha(&pkg);
    let registry=f.0.join("registry");fs::create_dir(&registry).unwrap();
    let link=f.0.join("link");symlink(&registry,&link).unwrap();
    let input=f.0.join("linked.durpkg");symlink(f.path(),&input).unwrap();
    let file=f.path();
    let publish=|root:&Path, file:&Path|typed_command(&["registry","publish",root.to_str().unwrap(),file.to_str().unwrap(),"--sha256",&pin,"--budget","100"]);
    assert!(publish(&link,&file).is_err());
    assert!(publish(&registry,&input).is_err());
    assert_eq!(fs::read_dir(&registry).unwrap().count(),0);
    let store=registry.join(format!("{pin}.durpkg"));symlink(&file,&store).unwrap();
    assert!(publish(&registry,&file).is_err());
    assert!(typed_command(&["registry","verify",registry.to_str().unwrap(),"--sha256",&pin,"--budget","100"]).is_err());
    assert_eq!(fs::read(&file).unwrap(),pkg);
    assert!(fs::symlink_metadata(&store).unwrap().file_type().is_symlink());
    assert_eq!(fs::read_dir(&registry).unwrap().count(),1);
}

#[test]
fn registry_two_publishers_cannot_replace_each_other() {
    let f=Fixture::new(true); let lock=f.build();f.pack(&lock,"100").unwrap();
    let pkg=fs::read(f.path()).unwrap();let pin=sha(&pkg);
    let registry=f.0.join("registry");fs::create_dir(&registry).unwrap();
    let source=f.path();
    let mut children=Vec::new();
    for binary in [env!("CARGO_BIN_EXE_dur-genesis"),env!("CARGO_BIN_EXE_dur")] {
        children.push(Command::new(binary).args(["typed","registry","publish",registry.to_str().unwrap(),source.to_str().unwrap(),"--sha256",&pin,"--budget","100"]).stdout(std::process::Stdio::piped()).stderr(std::process::Stdio::piped()).spawn().unwrap());
    }
    let results=children.into_iter().map(|c|c.wait_with_output().unwrap()).collect::<Vec<_>>();
    assert_eq!(results.iter().filter(|o|o.status.success()).count(),1,"{results:?}");
    assert_eq!(fs::read(registry.join(format!("{pin}.durpkg"))).unwrap(),pkg);
    assert_eq!(fs::read_dir(registry).unwrap().count(),1);
}

#[test]
fn registry_restores_exact_complete_editable_project() {
    for multi in [false,true] {
        let f=Fixture::new(multi);
        let lock=f.build();f.pack(&lock,"100").unwrap();
        let data=fs::read(f.path()).unwrap();let pin=sha(&data);
        let registry=f.0.join("registry");fs::create_dir(&registry).unwrap();
        let reg=registry.to_str().unwrap();
        typed_command(&["registry","publish",reg,f.path().to_str().unwrap(),"--sha256",&pin,"--budget","100"]).unwrap();
        for (i,binary) in [env!("CARGO_BIN_EXE_dur-genesis"),env!("CARGO_BIN_EXE_dur")].iter().enumerate() {
            let dest=f.0.join(format!("restored{i}"));
            let run=|p:&str,b:&str,s:&str|Command::new(binary).args(["typed","registry","restore",reg,"--sha256",p,"--budget",b,"--slot-budget",s,"--into",dest.to_str().unwrap()]).output().unwrap();
            for (p,b,s) in [(&pin[..],"1","100"),(&pin[..],"100","0"),(&"0".repeat(64),"100","100"),("../escape","100","100")] {
                assert!(!run(p,b,s).status.success());assert!(!dest.exists());
            }
            let result=run(&pin,"100","100");assert!(result.status.success(),"{result:?}");
            let json=String::from_utf8_lossy(&result.stdout);assert!(json.contains(r#""action":"registry-restored""#));assert!(json.contains(r#""executed":false"#));
            let names=if multi{vec!["dur.project","main.dur","util.dur","dur.lock","project.durir"]}else{vec!["dur.project","main.dur","dur.lock","project.durir"]};
            assert_eq!(fs::read_dir(&dest).unwrap().count(),names.len());
            for n in names{assert_eq!(fs::read(dest.join(n)).unwrap(),fs::read(f.0.join(n)).unwrap());}
            let check=Command::new(binary).args(["typed","project","check",dest.to_str().unwrap()]).output().unwrap();
            assert!(check.status.success(),"{check:?}");
            let vm=Command::new(binary).args(["typed","project","run",dest.to_str().unwrap()]).output().unwrap();
            assert!(vm.status.success());assert!(String::from_utf8_lossy(&vm.stdout).contains(r#""int":"42""#));
            fs::write(dest.join("main.dur"),b"int main(){return 43;}").unwrap();
            assert!(!run(&pin,"100","100").status.success());
            assert_eq!(fs::read(dest.join("main.dur")).unwrap(),b"int main(){return 43;}");
            assert!(typed_command(&["project","check",dest.to_str().unwrap()]).is_err());
        }
        assert_eq!(fs::read(registry.join(format!("{pin}.durpkg"))).unwrap(),data);
        assert_eq!(fs::read_dir(&registry).unwrap().count(),1);
    }
}

#[test]
fn registry_inventory_is_bounded_sorted_and_not_authentication() {
    let a=Fixture::new(false);let b=Fixture::new(true);
    a.pack(&a.build(),"100").unwrap();b.pack(&b.build(),"100").unwrap();
    let registry=a.0.join("registry");fs::create_dir(&registry).unwrap();
    let reg=registry.to_str().unwrap();
    let empty=typed_command(&["registry","inventory",reg,"--budget","100"]).unwrap();
    assert!(empty.contains(r#""entry_count":0"#));
    let mut pins=Vec::new();
    for f in [&a,&b] {
        let data=fs::read(f.path()).unwrap();let pin=sha(&data);
        typed_command(&["registry","publish",reg,f.path().to_str().unwrap(),"--sha256",&pin,"--budget","100"]).unwrap();
        pins.push((pin,data));
    }
    pins.sort_by(|a,b|a.0.cmp(&b.0));
    let snapshot=||pins.iter().map(|(pin,_)|fs::read(registry.join(format!("{pin}.durpkg"))).unwrap()).collect::<Vec<_>>();
    let before=snapshot();
    for binary in [env!("CARGO_BIN_EXE_dur-genesis"),env!("CARGO_BIN_EXE_dur")] {
        let call=|budget:&str,slots:&str|Command::new(binary).args(["typed","registry","inventory",reg,"--budget",budget,"--slot-budget",slots]).output().unwrap();
        let o=call("100","100");assert!(o.status.success(),"{o:?}");
        let report=String::from_utf8_lossy(&o.stdout);
        assert!(report.contains(r#""entry_count":2"#));
        assert!(report.contains(r#""signature_verified":false,"executed":false"#));
        assert!(report.contains("local self-consistency only; no trusted external pins"));
        assert!(report.find(&pins[0].0).unwrap()<report.find(&pins[1].0).unwrap());
        for (budget,slots) in [("0","100"),("1","100"),("100","0")] {
            assert!(!call(budget,slots).status.success());
        }
        assert_eq!(snapshot(),before);
        let invalid=registry.join("notes.txt");fs::write(&invalid,b"keep").unwrap();
        assert!(!call("100","100").status.success());assert_eq!(fs::read(&invalid).unwrap(),b"keep");fs::remove_file(invalid).unwrap();
        let obj=registry.join(format!("{}.durpkg",pins[0].0));fs::write(&obj,b"corrupt").unwrap();
        assert!(!call("100","100").status.success());assert_eq!(fs::read(&obj).unwrap(),b"corrupt");fs::write(&obj,&pins[0].1).unwrap();
        assert_eq!(snapshot(),before);
    }
    for i in 0..31{fs::write(registry.join(format!("{:064x}.durpkg",i)),b"x").unwrap();}
    let refused=typed_command(&["registry","inventory",reg,"--budget","100"]).unwrap_err();
    assert!(refused.contains("inventory object count limit"));
    assert_eq!(fs::read_dir(&registry).unwrap().count(),33);
}
