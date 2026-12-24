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
fn signed_shift_exports_via_dur_convert() {
    let dir = temp_dir::reserve("genesis-ir7-morph");
    let cases = [
        ("1 << 0", Some(1)),
        ("0 << 63", Some(0)),
        ("-1 << 63", Some(i64::MIN)),
        ("-2 << 62", Some(i64::MIN)),
        ("1 << 62", Some(1i64 << 62)),
        ("9223372036854775807 << 0", Some(i64::MAX)),
        ("(-9223372036854775807 - 1) << 0", Some(i64::MIN)),
        ("4611686018427387903 << 1", Some(i64::MAX - 1)),
        ("-4611686018427387904 << 1", Some(i64::MIN)),
        ("1 << 63", None),
        ("-2 << 63", None),
        ("4611686018427387904 << 1", None),
        ("-4611686018427387905 << 1", None),
        ("(-9223372036854775807 - 1) << 1", None),
        ("1 << -1", None),
        ("0 << 64", None),
        ("0 << 9223372036854775807", None),
        ("-7 >> 1", Some(-4)),
        ("-1 >> 63", Some(-1)),
        ("(-9223372036854775807 - 1) >> 63", Some(-1)),
        ("9223372036854775807 >> 63", Some(0)),
        ("-7 >> 0", Some(-7)),
        ("(-9223372036854775807 - 1) >> 0", Some(i64::MIN)),
        ("7 >> -1", None),
        ("0 >> 64", None),
        ("1 >> (-9223372036854775807 - 1)", None),
        ("1 + 2 << 3 - 1", Some(12)),
        ("7 << 1 >> 2", Some(3)),
        ("(-7 >> 1) & 7", Some(4)),
        ("(1 / 0) << 64", None),
        ("(9223372036854775807 + 1) >> 64", None),
    ];
    let mut fixtures: Vec<_> = cases
        .iter()
        .map(|(expression, value)| (format!("int main() {{ return {expression}; }}"), *value))
        .collect();
    fixtures.push(("int mask(int a, int b) { int m = a >> b; if (a < 0) { return m << b; } else { return 1 << 64; } } int main() { return mask(-7, 1); }".into(),Some(-8)));
    for (i, (program, expected)) in fixtures.into_iter().enumerate() {
        let source = dir.join(format!("case{i}.dur"));
        let m = lower(&program).unwrap();
        assert!(m.encode().starts_with("DURIR 7 i64-checked"));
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
                        &["-Copt-level=2", "-Dwarnings"][..],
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
fn malformed_shift_ir_refused_and_source_only_shifts_rejected() {
    for op in [Op::Shl, Op::Shr] {
        let mut invalid = lower("int main() { return 7; }").unwrap();
        invalid.functions[0].ops.push(op);
        assert!(genesis_morph::emit(&invalid, "c").is_err());
        assert!(genesis_morph::emit(&invalid, "rust").is_err());
        assert!(genesis_python::emit(&invalid).is_err());
    }
    for op in ["<<", ">>"] {
        let c = format!("#include <stdint.h>\nint64_t main(void) {{ return 1 {op} 2; }}");
        let rust = format!("fn main()->i64 {{ 1i64 {op} 2i64 }}");
        let python = format!("def main() -> int:\n    return 1 {op} 2\n");
        assert!(durc::next::genesis_import_c::import_c(&c).is_err());
        assert!(durc::next::genesis_import_rust::import_rust(&rust).is_err());
        assert!(durc::next::genesis_import_python::import_python(&python).is_err());
    }
}
