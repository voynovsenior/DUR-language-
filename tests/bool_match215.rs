#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn boolean_cases_lower_to_a_checked_branch_in_each_profile() {
    let source = r#"
        int choice(bool value) {
            match(value) {
                false => { int local=0; return local; },
                true => { return 42; },
            }
        }
        int main() {
            mut int side=1;
            match(choice(true)==42) {
                true => { int side=6; if(side!=6){return 0;} },
                _ => { return 0; },
            }
            if(side!=1){return 0;}
            match(false) { true => { return 0; }, _ => { return choice(true); } }
        }
    "#;
    assert!(
        durc::next::check_deterministic(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    let dir = temp_dir::reserve("dur-bool-match");
    let file = dir.join("main.dur");
    fs::write(&file, source).unwrap();
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for mode in ["run", "run-deterministic"] {
        let response = Command::new(cli).arg(mode).arg(&file).output().unwrap();
        assert!(
            response.status.success() && response.stderr.is_empty(),
            "{response:?}"
        );
        assert_eq!(String::from_utf8_lossy(&response.stdout).trim(), "42");
    }

    let effect = r#"
        bool once(){int sent=print_text("once");return true;}
        int main(){
            match(once()){
                true => {return 42;},
                false => {int sent=print_text("wrong");return sent;},
            }
        }
    "#;
    fs::write(&file, effect).unwrap();
    assert!(durc::next::check_deterministic(effect).is_err());
    let response = Command::new(cli).arg("run").arg(&file).output().unwrap();
    assert!(
        response.status.success() && response.stderr.is_empty(),
        "{response:?}"
    );
    assert_eq!(
        String::from_utf8_lossy(&response.stdout)
            .lines()
            .collect::<Vec<_>>(),
        ["once", "42"]
    );
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn rejects_partial_repeated_mixed_and_nonboolean_cases() {
    let cases = [
        (
            "int main(){match(true){true=>{return 42;}}}",
            "must cover true and false",
        ),
        (
            "int main(){match(true){true=>{return 1;},true=>{return 42;}}}",
            "duplicate Boolean match label",
        ),
        (
            "int main(){match(true){true=>{return 1;},false=>{return 2;},_=>{return 42;}}}",
            "Boolean match arms",
        ),
        (
            "int main(){match(1){true=>{return 1;},false=>{return 42;}}}",
            "expected Bool",
        ),
        (
            "int main(){match(true){true=>{return 1;},Option::None=>{return 42;}}}",
            "expected '=>'",
        ),
    ];
    for (source, message) in cases {
        let failure = durc::next::check(source).expect_err(source);
        assert!(failure.contains(message), "expected {message:?}: {failure}");
    }
}
