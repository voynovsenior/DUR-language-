#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::{
    genesis::{lower, Op},
    genesis_go,
};
use std::fs;
use std::process::Command;

fn fixtures() -> Vec<(String, Option<i64>)> {
    let mut fixtures: Vec<(String,Option<i64>)> = [
        (include_str!("../examples/genesis/morph_demo.dur"),42),
        (include_str!("../examples/genesis/calls_demo.dur"),49),
        (include_str!("../examples/genesis/branch_demo.dur"),42),
        (include_str!("../examples/genesis/nested_demo.dur"),4),
        (include_str!("../examples/genesis/divrem_demo.dur"),-32),
        (include_str!("../examples/genesis/bitwise_demo.dur"),11),
        (include_str!("../examples/genesis/shift_demo.dur"),22),
        (include_str!("../examples/genesis/logical_demo.dur"),42),
        (include_str!("../examples/genesis/bool_demo.dur"),42),
        ("int early(int a, int b) { return a - b; } int main() { return early(20, later(3)); } int later(int x) { return x * x; }",11),
        ("int main() { int unused = 9; return 42; }",42),
        ("int main() { if (false && 1/0>0) {return 1;} else {if(true || 1/0>0){return 42;}else{return 0;}}}",42),
        ("int main() { if (1 <= 2 && 2 != 3 && 4 >= 3 && 5 > 4) {return 7;}else{return 0;} }",7),
        ("int fn_name(int defer) { return defer; } int main() {return fn_name(42);}",42),
    ].into_iter().map(|(s,v)|(s.to_owned(),Some(v))).collect();
    for (expr, value) in [
        ("9223372036854775807 + 1", None),
        ("(-9223372036854775807 - 1) - 1", None),
        ("(-9223372036854775807 - 1) * -1", None),
        ("-((-9223372036854775807 - 1))", None),
        ("(-9223372036854775807 - 1) * 1", Some(i64::MIN)),
        ("-7 / 3", Some(-2)),
        ("7 / -3", Some(-2)),
        ("-7 % 3", Some(-1)),
        ("7 % -3", Some(1)),
        ("1 / 0", None),
        ("1 % 0", None),
        ("(-9223372036854775807 - 1) / -1", None),
        ("(-9223372036854775807 - 1) % -1", None),
        ("(-7) & 3", Some(1)),
        ("(-7) | 3", Some(-5)),
        ("(-7)^3", Some(-6)),
        ("~9223372036854775807", Some(i64::MIN)),
        ("-1 << 63", Some(i64::MIN)),
        ("1 << 63", None),
        ("-2 << 63", None),
        ("0 << 63", Some(0)),
        ("-7 >> 1", Some(-4)),
        ("(-9223372036854775807 - 1) >> 63", Some(-1)),
        ("1 << -1", None),
        ("1 >> 64", None),
        ("0 << 9223372036854775807", None),
    ] {
        fixtures.push((format!("int main() {{ return {expr}; }}"), value));
    }
    fixtures.push(("int main() { int unused = 1 / 0; return 42; }".into(), None));
    fixtures.push((
        "int choose(int a, int b) { return a; } int main() { return choose(42,1/0); }".into(),
        None,
    ));
    fixtures
}

#[test]
fn go_exports_all_profiles_structurally_without_go_sdk() {
    let dir = temp_dir::reserve("genesis-go-structural");
    for (i, (program, want)) in fixtures().into_iter().enumerate() {
        let module = lower(&program).unwrap();
        let source = dir.join(format!("case{i}.dur"));
        let target = dir.join(format!("case{i}.go"));
        fs::write(&source, &program).unwrap();
        let output = Command::new(env!("CARGO_BIN_EXE_dur"))
            .arg("convert")
            .arg(&source)
            .args(["--to", "go", "--out"])
            .arg(&target)
            .output()
            .unwrap();
        assert!(output.status.success(), "{program}: {output:?}");
        let rendered = fs::read_to_string(target).unwrap();
        assert_eq!(rendered, genesis_go::emit(&module).unwrap());
        assert!(rendered.contains("package main"));
        assert!(rendered.contains("func dur_fn_main() (int64, bool)"));
        assert!(rendered.contains("fmt.Println(result)"));
        assert!(!rendered.contains("os/exec"));
        let vm = durc::next::genesis_vm::execute(&module, "main", &[], 65_536, 0)
            .unwrap()
            .outcome;
        match (want, vm) {
            (Some(expected), durc::next::genesis_vm::Outcome::Value(actual)) => {
                assert_eq!(actual, expected)
            }
            (None, durc::next::genesis_vm::Outcome::Trap(_)) => {}
            other => panic!("fixture reference outcome mismatch: {other:?}"),
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
#[ignore = "explicit native Go SDK gate: set DUR_GO_PATH and run with --ignored"]
fn actual_go_exports_execute_all_admitted_profiles() {
    let dir = temp_dir::reserve("genesis-go-export");
    let go = std::env::var_os("DUR_GO_PATH").expect("explicit Go SDK gate requires DUR_GO_PATH");
    let version = Command::new(&go)
        .arg("version")
        .output()
        .expect("Go compiler required: set DUR_GO_PATH");
    assert!(
        version.status.success()
            && String::from_utf8_lossy(&version.stdout).starts_with("go version go"),
        "Go compiler unavailable: set DUR_GO_PATH; {version:?}"
    );
    for (i, (program, want)) in fixtures().into_iter().enumerate() {
        let module = lower(&program).unwrap_or_else(|e| panic!("{program}: {e}"));
        let src = dir.join(format!("case{i}.dur"));
        let code = dir.join(format!("case{i}.go"));
        let exe = dir.join(format!("case{i}{}", std::env::consts::EXE_SUFFIX));
        fs::write(&src, &program).unwrap();
        let converted = Command::new(env!("CARGO_BIN_EXE_dur"))
            .arg("convert")
            .arg(&src)
            .args(["--to", "go", "--out"])
            .arg(&code)
            .output()
            .unwrap();
        assert!(converted.status.success(), "{program}: {converted:?}");
        let rendered = fs::read_to_string(&code).unwrap();
        assert_eq!(rendered, genesis_go::emit(&module).unwrap());
        let build = Command::new(&go)
            .args(["build", "-trimpath", "-o"])
            .arg(&exe)
            .arg(&code)
            .current_dir(&dir)
            .env("GOENV", "off")
            .env("GOFLAGS", "")
            .env("GOTOOLCHAIN", "local")
            .env("GO111MODULE", "off")
            .env("GOWORK", "off")
            .env("GOPROXY", "off")
            .env("GOSUMDB", "off")
            .env("CGO_ENABLED", "0")
            .env_remove("GOOS")
            .env_remove("GOARCH")
            .env("GOCACHE", dir.join("gocache"))
            .env("GOPATH", dir.join("gopath"))
            .output()
            .unwrap();
        assert!(build.status.success(), "{program}: {build:?}");
        let run = Command::new(&exe).output().unwrap();
        if let Some(value) = want {
            assert!(run.status.success(), "{program}: {run:?}");
            assert!(run.stderr.is_empty());
            assert_eq!(
                String::from_utf8_lossy(&run.stdout).trim(),
                value.to_string()
            );
        } else {
            assert_eq!(run.status.code(), Some(1), "{program}: {run:?}");
            assert!(run.stdout.is_empty());
            let generic = module.functions.iter().any(|f| {
                f.ops
                    .iter()
                    .any(|op| matches!(op, Op::Div | Op::Rem | Op::Shl | Op::Shr))
            });
            assert_eq!(
                String::from_utf8_lossy(&run.stderr).trim(),
                if generic {
                    "DUR: arithmetic trap"
                } else {
                    "DUR: arithmetic trap: overflow"
                }
            );
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn go_rejects_malformed_ir_and_has_no_source_import() {
    for op in [Op::Add, Op::Shl, Op::Div, Op::BranchFalse(0), Op::Call(99)] {
        let mut m = lower("int main(){return 1;}").unwrap();
        m.functions[0].ops.push(op);
        assert!(genesis_go::emit(&m).is_err());
    }
    let dir = temp_dir::reserve("genesis-no-go-import");
    let src = dir.join("source.go");
    fs::write(&src, "package main\nfunc main(){}\n").unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur"))
        .arg("import-source")
        .arg(&src)
        .args(["--from", "go"])
        .output()
        .unwrap();
    assert!(!result.status.success());
    fs::remove_dir_all(dir).unwrap();
}
