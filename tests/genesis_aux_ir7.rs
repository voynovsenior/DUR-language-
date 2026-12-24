#![forbid(unsafe_code)]
use durc::next::{
    genesis::{decode, lower, Op},
    genesis_project::command,
    genesis_recover::recover,
    genesis_shield::plan,
    genesis_vm::{execute, Outcome, TrapKind},
};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};
static SERIAL: AtomicU64 = AtomicU64::new(0);

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "genesis-ir7-aux-{}-{}",
            std::process::id(),
            SERIAL.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn cli(args: &[&str]) -> String {
    let output = Command::new(env!("CARGO_BIN_EXE_dur-genesis"))
        .args(args)
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "CLI failure: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    String::from_utf8(output.stdout).unwrap()
}

#[test]
fn shift_recovery_and_resource_bounds() {
    let src = "int shift(int a,int b){return (a<<b)>>1;} int main(){int n=2; if(n>0){return shift(-3,n);}else{return 1<<64;}}";
    let original = lower(src).unwrap();
    let wire = original.encode();
    assert!(wire.starts_with("DURIR 7 i64-checked\n"));
    let decoded = decode(&wire).unwrap();
    assert_eq!(decoded.encode(), wire);
    let canonical = recover(&decoded).unwrap();
    assert!(canonical.contains(" << ") && canonical.contains(" >> "));
    let recovered = lower(&canonical).unwrap();
    assert_eq!(recover(&recovered).unwrap(), canonical);
    for (a,b) in decoded.functions.iter().zip(recovered.functions.iter()) {
        assert_eq!((&a.name,&a.params,&a.ops),(&b.name,&b.params,&b.ops));
    }
    let report = execute(&recovered,"main",&[],1000,64).unwrap();
    assert_eq!(report.outcome,Outcome::Value(-6));
    let envelope = plan(&recovered,"main").unwrap();
    assert!(report.fuel_used <= envelope.max_fuel);
    assert_eq!(envelope.max_call_depth,2);
    for event in &report.trace {
        assert!(event.stack.len() <= envelope.max_frame_stack);
        assert!(event.locals.len() <= envelope.max_frame_locals);
    }
    let m = lower("int main(){return 1<<2;}").unwrap();
    let p = plan(&m,"main").unwrap();
    assert_eq!((p.max_fuel,p.max_frame_stack,p.max_frame_locals),(3,2,0));
    assert!(p.require_budget(2).is_err());
    let mut broken = m;
    broken.functions[0].ops = vec![Op::Const(1),Op::Shr];
    assert!(plan(&broken,"main").is_err());
}

#[test]
fn invalid_shift_report_and_dpm_lock_still_exact() {
    let temp=Temp::new();
    let root=temp.0.join("shift-demo");
    let arg=root.to_str().unwrap();
    command(&["new",arg]).unwrap();
    let entry=root.join("main.dur");
    fs::write(&entry,"int main(){return 1 << 64;}\n").unwrap();
    command(&["project","lock",arg]).unwrap();
    assert!(command(&["project","check",arg]).unwrap().contains("DURIR 7"));
    let report=command(&["project","run",arg]).unwrap();
    assert!(report.contains(r#""kind":"invalid_shift""#) && report.contains(r#""pc":2"#));
    let m=lower(&fs::read_to_string(&entry).unwrap()).unwrap();
    assert!(matches!(execute(&m,"main",&[],100,0).unwrap().outcome,Outcome::Trap(t) if t.kind==TrapKind::InvalidShift));
    let lock=fs::read(root.join("dur.lock")).unwrap();
    fs::write(&entry,"int main(){return -8 >> 1;}\n").unwrap();
    assert!(command(&["project","run",arg]).is_err());
    assert_eq!(fs::read(root.join("dur.lock")).unwrap(),lock);
    fs::rename(root.join("dur.lock"),root.join("previous.lock")).unwrap();
    command(&["project","lock",arg]).unwrap();
    assert!(command(&["project","run",arg]).unwrap().contains(r#""value":"-4""#));
}

#[test]
fn cli_reports_new_profile_and_distinct_traps() {
    assert!(cli(&["--version"]).contains("IR6/IR7 experimental"));
    let caps=cli(&["capabilities"]);
    for profile in 1..=7 {
        assert!(caps.contains(&format!("DURIR {profile} i64-checked")));
    }
    let temp=Temp::new();
    let source=temp.0.join("test.dur");
    let arg=source.to_str().unwrap();
    for (body,op,kind) in [
        ("1 << 64","Shl","invalid_shift"),
        ("-1 >> -1","Shr","invalid_shift"),
        ("9223372036854775807 << 1","Shl","overflow"),
        ("1 / 0","Div","division_by_zero"),
    ] {
        fs::write(&source,format!("int main(){{return {body};}}")).unwrap();
        let report=cli(&["run",arg,"--trace","16"]);
        assert!(report.contains(&format!(r#""kind":"{kind}""#)),"{report}");
        assert!(report.contains(&format!(r#""op":"{op}","phase":"before""#)),"{report}");
        assert!(!report.contains(&format!(r#""op":"{op}","phase":"after""#)),"{report}");
    }
}
