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
fn signed_bitwise_exports_via_dur_convert() {
    let dir = temp_dir::reserve("genesis-ir6-morph");
    let cases = [
        ("~0", Some(-1)),
        ("~(-1)", Some(0)),
        ("~9223372036854775807", Some(i64::MIN)),
        ("~(~9223372036854775807)", Some(i64::MAX)),
        ("(-1) & 9223372036854775807", Some(i64::MAX)),
        ("(~9223372036854775807) | 9223372036854775807", Some(-1)),
        ("(~9223372036854775807) ^ (-1)", Some(i64::MAX)),
        ("(-7) & 3", Some(1)),
        ("(-7) | 3", Some(-5)),
        ("(-7) ^ 3", Some(-6)),
        ("9223372036854775807 ^ 9223372036854775807", Some(0)),
        ("3 | (4 & 6) ^ 1", Some(7)),
        ("(~0) + 9223372036854775807", Some(i64::MAX - 1)),
        ("(~0) & (1 / 0)", None),
    ];
    let mut fixtures: Vec<_> = cases
        .iter()
        .map(|(expression, value)| (format!("int main() {{ return {expression}; }}"), *value))
        .collect();
    fixtures.push(("int mask(int a, int b) { int m = a | b; if (a < 0) { return ~m; } else { return 1 / 0; } } int main() { return mask(-7, 3); }".into(),Some(4)));
    for (i, (program, expected)) in fixtures.into_iter().enumerate() {
        let source = dir.join(format!("case{i}.dur"));
        let m = lower(&program).unwrap();
        assert!(m.encode().starts_with("DURIR 6 i64-checked"));
        let regenerated = durc::next::genesis_recover::recover(&m).unwrap();
        let recovered = lower(&regenerated).unwrap();
        assert_eq!(m.functions.len(), recovered.functions.len());
        for (old, new) in m.functions.iter().zip(recovered.functions.iter()) {
            assert_eq!(old.ops, new.ops);
        }
        for target in ["c", "rust"] {
            let code = genesis_morph::emit(&m, target).unwrap();
            let imported =
                durc::next::genesis_morph_import::import_verified(&code, &m.encode(), target)
                    .unwrap();
            assert_eq!(imported, regenerated);
        }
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
fn malformed_bitwise_ir_refused() {
    for op in [Op::BitAnd, Op::BitOr, Op::BitXor] {
        let mut invalid = lower("int main() { return 7; }").unwrap();
        invalid.functions[0].ops.push(op);
        assert!(genesis_morph::emit(&invalid, "c").is_err());
        assert!(genesis_morph::emit(&invalid, "rust").is_err());
        assert!(genesis_python::emit(&invalid).is_err());
    }
}

#[test]
fn unary_underflow_and_out_of_profile_imports_are_refused() {
    let mut invalid = lower("int main() { return 7; }").unwrap();
    invalid.functions[0].ops = vec![Op::BitNot];
    assert!(genesis_morph::emit(&invalid, "c").is_err());
    assert!(genesis_morph::emit(&invalid, "rust").is_err());
    assert!(genesis_python::emit(&invalid).is_err());
    assert!(durc::next::genesis_recover::recover(&invalid).is_err());
    for (lang, source) in [
        (
            "c",
            durc::next::genesis_import_c::import_c(
                "#include <stdint.h>\nint64_t main(void) { return 3 & 7; }",
            )
            .unwrap(),
        ),
        (
            "rust",
            durc::next::genesis_import_rust::import_rust("fn main() -> i64 { 3i64 & 7i64 }")
                .unwrap(),
        ),
    ] {
        let imported = lower(&source).unwrap();
        assert!(imported.encode().starts_with("DURIR 6 "), "{lang}");
        assert_eq!(
            durc::next::genesis_vm::execute(&imported, "main", &[], 100, 0)
                .unwrap()
                .outcome,
            durc::next::genesis_vm::Outcome::Value(3),
            "{lang}"
        );
    }
    assert!(durc::next::genesis_import_c::import_c("int64_t main(){return 3<<7;}").is_err());
    assert!(
        durc::next::genesis_import_rust::import_rust("fn main() -> i64 { 3i64 << 64i64 }").is_err()
    );
}
