#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::{
    genesis::{lower, Op},
    genesis_import_c::import_c,
    genesis_import_python::import_python,
    genesis_import_rust::import_rust,
    genesis_vm::{execute, Outcome},
};
use std::fs;
use std::process::Command;

fn import(lang: &str, code: &str) -> Result<String, String> {
    match lang {
        "rust" => import_rust(code),
        "python" => import_python(code),
        _ => unreachable!(),
    }
}
fn source(lang: &str, expr: &str) -> String {
    if lang == "rust" {
        format!("fn main()->i64 {{ {expr} }}")
    } else {
        format!("def main() -> int:\n    return {expr}\n")
    }
}

#[test]
fn literal_shifts_match_actual_rust_and_python_and_emit_ir7() {
    let dir = temp_dir::reserve("genesis-foreign-shift-literals");
    for (i, (rust, python, want)) in [
        ("1i64 << 2i64", "1 << 2", 4),
        ("-1i64 << 63i64", "-1 << 63", i64::MIN),
        ("-2i64 << 62i64", "-2 << 62", i64::MIN),
        ("1i64 << 62i64", "1 << 62", 1i64 << 62),
        ("0i64 << 63i64", "0 << 63", 0),
        (
            "9223372036854775807i64 << 0i64",
            "9223372036854775807 << 0",
            i64::MAX,
        ),
        (
            "(-9223372036854775808i64) << 0i64",
            "(-9223372036854775808) << 0",
            i64::MIN,
        ),
        (
            "4611686018427387903i64 << 1i64",
            "4611686018427387903 << 1",
            i64::MAX - 1,
        ),
        (
            "-4611686018427387904i64 << 1i64",
            "-4611686018427387904 << 1",
            i64::MIN,
        ),
        ("-7i64 >> 1i64", "-7 >> 1", -4),
        (
            "-9223372036854775808i64 >> 63i64",
            "-9223372036854775808 >> 63",
            -1,
        ),
        (
            "9223372036854775807i64 >> 63i64",
            "9223372036854775807 >> 63",
            0,
        ),
        ("(-7i64) >> 0i64", "(-7) >> 0", -7),
        ("((1i64)) << ((2i64))", "((1)) << ((2))", 4),
        ("1i64 | 2i64 << 3i64 & 7i64", "1 | 2 << 3 & 7", 1),
        ("7i64 & 1i64 << 2i64", "7 & 1 << 2", 4),
        ("(-7i64 >> 1i64) ^ 3i64", "(-7 >> 1) ^ 3", -1),
    ]
    .into_iter()
    .enumerate()
    {
        for (lang, ext, expr) in [("rust", "rs", rust), ("python", "py", python)] {
            let code = source(lang, expr);
            let input = dir.join(format!("case{i}_{lang}.{ext}"));
            let output = dir.join(format!("case{i}_{lang}.dur"));
            fs::write(&input, &code).unwrap();
            let invoked = Command::new(env!("CARGO_BIN_EXE_dur"))
                .arg("import-source")
                .arg(&input)
                .args(["--from", lang, "--out"])
                .arg(&output)
                .output()
                .unwrap();
            assert!(invoked.status.success(), "{code}: {invoked:?}");
            let imported = fs::read_to_string(&output).unwrap();
            assert_eq!(imported, import(lang, &code).unwrap());
            let module = lower(&imported).unwrap();
            assert!(module.encode().starts_with("DURIR 7 i64-checked"));
            assert!(module.functions[0]
                .ops
                .iter()
                .any(|op| matches!(op, Op::Shl | Op::Shr)));
            assert_eq!(
                execute(&module, "main", &[], 65_536, 0).unwrap().outcome,
                Outcome::Value(want)
            );
            // Actual foreign execution only of our fixed, proved-safe fixtures.
            let trusted = dir.join(format!("native{i}_{lang}.{ext}"));
            let run = if lang == "rust" {
                fs::write(
                    &trusted,
                    format!(
                        "{}\nfn main() {{println!(\"{{}}\",source_main());}}",
                        code.replace("fn main(", "fn source_main(")
                    ),
                )
                .unwrap();
                let exe = dir.join(format!("native{i}{}", std::env::consts::EXE_SUFFIX));
                let built = Command::new("rustc")
                    .arg(&trusted)
                    .arg("-o")
                    .arg(&exe)
                    .output()
                    .unwrap();
                assert!(built.status.success(), "{code}: {built:?}");
                Command::new(&exe).output().unwrap()
            } else {
                fs::write(&trusted, format!("{code}\nprint(main())\n")).unwrap();
                Command::new(if cfg!(windows) { "python" } else { "python3" })
                    .args(["-I", "-B"])
                    .arg(&trusted)
                    .output()
                    .unwrap()
            };
            assert!(run.status.success(), "{run:?}");
            assert_eq!(
                String::from_utf8_lossy(&run.stdout).trim(),
                want.to_string()
            );
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn safe_shift_conditions_and_locals_preserve_precedence() {
    for (lang,code) in [
        ("rust","fn main()->i64 { let x:i64 = 1i64 << 2i64; if (1i64 << 2i64) == x && x == 4i64 {42i64}else{7i64} }"),
        ("python","def main() -> int:\n    x: int = 1 << 2\n    if (1 << 2) == x and x == 4:\n        return 42\n    else:\n        return 7\n"),
    ] {
        let dur=import(lang,code).unwrap();
        let module=lower(&dur).unwrap();
        assert_eq!(execute(&module,"main",&[],65_536,0).unwrap().outcome,Outcome::Value(42));
        assert!(module.encode().starts_with("DURIR 7 i64-checked"));
        assert_eq!(module.functions[0].ops.iter().filter(|o| matches!(o,Op::Shl)).count(),2);
    }
}

#[test]
fn rejects_unproved_shifts_and_unchanged_c_boundary() {
    for (rust, python) in [
        ("1i64 << 63i64", "1 << 63"),
        ("-2i64 << 63i64", "-2 << 63"),
        ("4611686018427387904i64 << 1i64", "4611686018427387904 << 1"),
        (
            "-4611686018427387905i64 << 1i64",
            "-4611686018427387905 << 1",
        ),
        ("1i64 << -1i64", "1 << -1"),
        ("1i64 >> -1i64", "1 >> -1"),
        ("0i64 << 64i64", "0 << 64"),
        ("0i64 >> 64i64", "0 >> 64"),
        ("0i64 << 9223372036854775807i64", "0 << 9223372036854775807"),
        (
            "1i64 << -9223372036854775808i64",
            "1 << -9223372036854775808",
        ),
        ("1i64 << 2i64 << 3i64", "1 << 2 << 3"),
        ("1i64 << (2i64 | 3i64)", "1 << (2 | 3)"),
        ("(!1i64) << 2i64", "(~1) << 2"),
        ("1i64 << unknown", "1 << unknown"),
        ("1i64 << 2i32", "1 << True"),
        ("1i64 < < 2i64", "1 < < 2"),
        ("1i64 << 2i64 + 1i64", "1 << 2 + 1"),
    ] {
        for (lang, expr) in [("rust", rust), ("python", python)] {
            let code = source(lang, expr);
            assert!(import(lang, &code).is_err(), "accepted {code}");
        }
    }
    for (lang, code) in [
        ("rust", "fn main()->i64 { let x:i64 = 2i64; x << 1i64 }"),
        ("rust", "fn main()->i64 { let x:i64 = 2i64; 1i64 >> x }"),
        (
            "python",
            "def main() -> int:\n    x: int = 2\n    return x << 1\n",
        ),
        (
            "python",
            "def main() -> int:\n    x: int = 2\n    return 1 >> x\n",
        ),
    ] {
        assert!(import(lang, code).is_err(), "accepted {code}");
    }
    for c in ["1 << 2", "-7 >> 1", "1 << -1", "1 << 64"] {
        assert!(import_c(&format!("int64_t main(void){{return {c};}}")).is_err());
    }
}
