#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::genesis::{lower, Op};
use durc::next::genesis_python::emit;
use std::{fs, process::Command};

#[test]
fn rejects_mutated_ir() {
    let m = lower("int main() { return 7; }").unwrap();
    for ops in [
        vec![],
        vec![Op::Arg(9)],
        vec![Op::Bind(0)],
        vec![Op::Call(0)],
        vec![Op::Const(1), Op::Const(2)],
        vec![Op::Const(1), Op::Const(2), Op::Eq, Op::BranchFalse(99)],
    ] {
        let mut bad = m.clone();
        bad.functions[0].ops = ops;
        assert!(emit(&bad).is_err());
    }
}

#[test]
fn standalone_scripts_preserve_result_and_trap() {
    let dir = temp_dir::reserve("genesis-python-source");
    let file = dir.join("generated.py");
    let cases = [
        ("int main(){return -(3-9)*7;}", Some(42)),
        ("int square(int x){return x*x;} int main(){int x=7;return square(x);}", Some(49)),
        ("int difference(int a,int b){return a-b;} int main(){return difference(9,7);}", Some(2)),
        ("int main(){return 9223372036854775807+1;}", None),
        ("int main(){int a=9223372036854775807+1;return 0;}", None),
        ("int square(int x){return x*x;} int main(){return square(3037000500);}", None),
        ("int main(){if(1<2){return 42;}else{return 9223372036854775807+1;}}", Some(42)),
        ("int main(){if(1>2){return 9223372036854775807+1;}else{return 42;}}", Some(42)),
        ("int main(){if(9223372036854775807+1>0){return 42;}else{return 0;}}", None),
        ("int main(){if(1<=2){return 9223372036854775807+1;}else{return 0;}}", None),
        ("int main(){return foo_21(3)+foo_5f21(2);} int foo_21(int x){return x*2;} int foo_5f21(int x){return x*4;}", Some(14)),
    ];
    for (source, want) in cases {
        fs::write(&file, emit(&lower(source).unwrap()).unwrap()).unwrap();
        let run = Command::new("python3").arg(&file).output().unwrap();
        if let Some(value) = want {
            assert_eq!(run.status.code(), Some(0), "{source}: {:?}", run.stderr);
            assert_eq!(String::from_utf8(run.stdout).unwrap(), format!("{value}\n"));
            assert!(run.stderr.is_empty());
        } else {
            assert_eq!(run.status.code(), Some(1), "{source}");
            assert!(run.stdout.is_empty());
            assert_eq!(run.stderr, b"DUR: arithmetic trap: overflow\n");
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn imported_functions_validate_public_parameter_domain() {
    let dir = temp_dir::reserve("genesis-python-import");
    let file = dir.join("generated.py");
    fs::write(
        &file,
        emit(
            &lower(
                "int identity(int a){return a;} int ignore(int a){return 7;} int main(){return 0;}",
            )
            .unwrap(),
        )
        .unwrap(),
    )
    .unwrap();
    let test = r#"
import runpy, sys
module = runpy.run_path(sys.argv[1])
class FakeInt(int): pass
for function in (module['dur_fn_identity'], module['dur_fn_ignore']):
    for value in (True, False, 2.0, '5', FakeInt(3), None):
        try:
            function(value)
        except TypeError:
            pass
        else:
            raise AssertionError('accepted non-exact integer')
    for value in (1<<63, -(1<<63)-1):
        try:
            function(value)
        except module['DurOverflow']:
            pass
        else:
            raise AssertionError('accepted out-of-range argument')
assert module['dur_fn_identity'](-(1<<63)) == -(1<<63)
assert module['dur_fn_identity']((1<<63)-1) == (1<<63)-1
"#;
    let run = Command::new("python3")
        .args(["-c", test])
        .arg(&file)
        .output()
        .unwrap();
    assert!(
        run.status.success(),
        "{}",
        String::from_utf8_lossy(&run.stderr)
    );
    fs::remove_dir_all(dir).unwrap();
}
