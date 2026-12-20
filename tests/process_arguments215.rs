#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::ffi::OsString;
use std::fs;
use std::path::Path;
use std::process::Command;

fn run(exe: &Path, args: &[OsString], expected: i64) {
    let output = Command::new(exe)
        .args(args)
        .env_remove("DUR_STORAGE_ROOT")
        .env_remove("DUR_NET_ADDR")
        .output()
        .unwrap();
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    assert_eq!(
        String::from_utf8_lossy(&output.stdout).trim(),
        expected.to_string()
    );
}

fn repeated(n: usize, value: &str) -> Vec<OsString> {
    (0..n).map(|_| value.into()).collect()
}

#[test]
fn process_argument_view_is_bounded_read_only_and_effectful() {
    let source = r#"
        int main(){
            match(arg_text(-1)){Option::Some(_)=>{return -6;},Option::None=>{}}
            match(arg_count()){
                Option::None=>{
                    match(arg_text(0)){Option::None=>{return -1;},Option::Some(_)=>{return -5;}}
                },
                Option::Some(n)=>{
                    match(arg_text(n)){Option::Some(_)=>{return -4;},Option::None=>{}}
                    if(n==0){return 0;}
                    match(arg_text(0)){
                        Option::None=>{return -3;},
                        Option::Some(first)=>{
                            mut int i=0;
                            while(i<5000){
                                match(arg_text(0)){Option::None=>{return -2;},Option::Some(_) => {}}
                                i+=1;
                            }
                            return n*10000+text_len(first);
                        }
                    }
                }
            }
        }"#;
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    assert!(durc::next::check_deterministic(source).is_err());
    let pure = "pure Option<string> value(){return arg_text(0);}int main(){return 42;}";
    let error = durc::next::check(pure).expect_err(pure);
    assert!(
        error.contains("external effect") && error.contains("arg_text"),
        "{error}"
    );

    let folder = temp_dir::reserve("dur215-process-arguments");
    let file = folder.join("main.dur");
    let exe = folder.join(format!("arg-view{}", std::env::consts::EXE_SUFFIX));
    fs::write(&file, source).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["build", "--profile", "speed"])
        .arg(&file)
        .arg(&exe)
        .env("CARGO_NET_OFFLINE", "true")
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    let long = format!("{}x", "界".repeat(1365));
    run(&exe, &[], 0);
    run(&exe, &["".into()], 10000);
    run(&exe, &["A🦀".into(), "é".into()], 20005);
    run(&exe, &repeated(64, ""), 640000);
    run(&exe, &repeated(65, ""), -1);
    run(&exe, &[long.clone().into()], 14096);
    run(&exe, &[format!("{long}x").into()], -1);
    run(&exe, &repeated(16, &long), 164096);
    let mut over_total = repeated(16, &long);
    over_total.push("x".into());
    run(&exe, &over_total, -1);
    #[cfg(unix)]
    {
        use std::os::unix::ffi::OsStringExt;
        run(
            &exe,
            &["ordinary".into(), OsString::from_vec(vec![0xff])],
            -1,
        );
    }
    fs::remove_dir_all(folder).unwrap();
}
