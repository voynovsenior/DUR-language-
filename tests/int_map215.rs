#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{check, check_deterministic};
use std::fs;
use std::process::Command;

#[test]
fn bounded_int_map_preserves_branches_and_checks_key_types() {
    let source = r#"
        int main(){
            IntMap empty=int_map_new();
            IntMap first=int_map_set(empty,-9223372036854775808,40);
            IntMap second=int_map_set(first,9223372036854775807,2);
            IntMap branch=int_map_set(first,-9223372036854775808,0);
            IntMap removed=int_map_remove(second,9223372036854775807);
            if(int_map_len(empty)!=0||int_map_len(first)!=1||int_map_len(second)!=2
                ||int_map_len(removed)!=1||int_map_len(branch)!=1){return 0;}
            mut int left=0;
            match(int_map_get(second,-9223372036854775808)){
                Option::Some(n)=>{left=n;},Option::None=>{return 0;}
            }
            match(int_map_get(removed,9223372036854775807)){
                Option::Some(_)=>{return 0;},Option::None=>{}
            }
            match(int_map_get(second,9223372036854775807)){
                Option::Some(n)=>{return left+n;},Option::None=>{return 0;}
            }
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    assert!(check_deterministic(source).is_err());
    let bad = "int main(){IntMap a=int_map_new();IntMap b=int_map_set(a,true,42);return int_map_len(b);}";
    let error = check(bad).unwrap_err();
    assert!(error.contains("type mismatch"), "{error}");
    let dir = temp_dir::reserve("dur-int-map");
    let main = dir.join("main.dur");
    fs::write(&main,source).unwrap();
    let result=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&main).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(result.status.success(), "{result:?}");
    assert!(result.stderr.is_empty(), "{result:?}");
    assert_eq!(String::from_utf8_lossy(&result.stdout).replace("\r\n","\n"),"42\n");
}

#[test]
fn map_entry_and_retained_history_limits_trap_separately() {
    let dir = temp_dir::reserve("dur-map-quotas");
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let mut cases = Vec::new();
    for (stem, upper, key, expected) in [
        ("entries", 1025, "index", "int map entry limit"),
        ("history", 3000, "0", "int map history limit"),
    ] {
        let src = dir.join(format!("{stem}.dur"));
        let exe = dir.join(if cfg!(windows) { format!("{stem}.exe") } else { stem.into() });
        let source = format!(
            "int main(){{mut IntMap m=int_map_new();for(int index in 0..{upper}){{m=int_map_set(m,{key},index);}}return int_map_len(m);}}"
        );
        assert!(check(&source).is_ok(), "{:?}", check(&source));
        fs::write(&src, source).unwrap();
        cases.push((src, exe, expected));
    }
    let mut command = Command::new(cli);
    command.args(["build-batch", "--profile", "speed"]);
    for (src, exe, _) in &cases {
        command.arg(src).arg(exe);
    }
    let built = command.output().unwrap();
    assert!(built.status.success(), "{built:?}");
    assert!(built.stderr.is_empty(), "{built:?}");
    for (_, exe, marker) in cases {
        let ran = Command::new(exe).output().unwrap();
        assert_eq!(ran.status.code(), Some(1), "{ran:?}");
        assert!(ran.stdout.is_empty(), "{ran:?}");
        assert_eq!(
            String::from_utf8_lossy(&ran.stderr).replace("\r\n", "\n"),
            format!("DUR runtime error: {marker}\n")
        );
    }
    fs::remove_dir_all(dir).unwrap();
}
