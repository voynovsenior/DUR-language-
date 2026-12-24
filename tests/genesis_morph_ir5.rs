#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::{
    genesis::{lower, Op},
    genesis_morph, genesis_python,
};
use std::fs;
use std::process::Command;

#[test]
fn signed_div_rem_exports_via_dur_convert() {
    let dir = temp_dir::reserve("genesis-ir5-morph");
    let cases = [
        ("-7 / 3", Some(-2)),
        ("7 / -3", Some(-2)),
        ("-7 / -3", Some(2)),
        ("-7 % 3", Some(-1)),
        ("7 % -3", Some(1)),
        ("-7 % -3", Some(-1)),
        ("9223372036854775807 / 3", Some(3074457345618258602)),
        ("(-9223372036854775807 - 1) / 1", Some(i64::MIN)),
        ("(-9223372036854775807 - 1) % 3", Some(-2)),
        ("1 / 0", None),
        ("1 % 0", None),
        ("(-9223372036854775807 - 1) / -1", None),
        ("(-9223372036854775807 - 1) % -1", None),
        ("(12 / 5) * 10 + 12 % 5", Some(22)),
    ];
    let mut fixtures: Vec<_> = cases
        .iter()
        .map(|(expression, value)| (format!("int main() {{ return {expression}; }}"), *value))
        .collect();
    fixtures.push((
        "int main() { if (2 == 2) { return 7; } else { return 1 / 0; } }".into(),
        Some(7),
    ));
    for (i, (program, expected)) in fixtures.into_iter().enumerate() {
        let source = dir.join(format!("case{i}.dur"));
        fs::write(&source, program).unwrap();
        for (target, ext) in [("c", "c"), ("rust", "rs"), ("python", "py")] {
            let code = dir.join(format!("case{i}.{ext}"));
            let exe = dir.join("sample");
            let convert = Command::new(env!("CARGO_BIN_EXE_dur"))
                .arg("convert")
                .arg(&source)
                .args(["--to", target, "--out"])
                .arg(&code)
                .output()
                .unwrap();
            assert!(convert.status.success(), "{target}: {convert:?}");
            let run = if target == "python" {
                Command::new("python3").arg(&code).output().unwrap()
            } else {
                let (compiler, flags) = if target == "c" {
                    (
                        "cc",
                        &[
                            "-std=c11",
                            "-O2",
                            "-pedantic-errors",
                            "-Wall",
                            "-Wextra",
                            "-Werror",
                            // Clang diagnoses unused canonical static-inline helpers.
                            // Keep the warning, not an error: changing generated C bytes
                            // would invalidate exact sidecar imports from older profiles.
                            "-Wno-error=unused-function",
                            "-fsanitize=undefined",
                            "-fno-sanitize-recover=all",
                        ][..],
                    )
                } else {
                    (
                        "rustc",
                        &["--edition=2021", "-Copt-level=2", "-Dwarnings"][..],
                    )
                };
                let compile = Command::new(compiler)
                    .args(flags)
                    .arg(&code)
                    .arg("-o")
                    .arg(&exe)
                    .output()
                    .unwrap();
                assert!(compile.status.success(), "{target}: {compile:?}");
                Command::new(&exe).output().unwrap()
            };
            if let Some(value) = expected {
                assert!(run.status.success(), "{target}: {run:?}");
                assert!(run.stderr.is_empty());
                assert_eq!(run.stdout, format!("{value}\n").as_bytes());
            } else {
                assert_eq!(run.status.code(), Some(1), "{target}: {run:?}");
                assert!(run.stdout.is_empty());
                assert_eq!(run.stderr, b"DUR: arithmetic trap\n");
            }
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn malformed_div_rem_ir_refused() {
    for op in [Op::Div, Op::Rem] {
        let mut invalid = lower("int main() { return 7; }").unwrap();
        invalid.functions[0].ops.push(op);
        assert!(genesis_morph::emit(&invalid, "c").is_err());
        assert!(genesis_morph::emit(&invalid, "rust").is_err());
        assert!(genesis_python::emit(&invalid).is_err());
    }
}
