#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::{
    genesis::lower,
    genesis_import_c::import_c,
    genesis_import_python::import_python,
    genesis_import_rust::import_rust,
    genesis_vm::{execute, Outcome, TrapKind},
};
use std::fs;
use std::process::Command;

fn import(lang: &str, source: &str) -> Result<String, String> {
    match lang {
        "c" => import_c(source),
        "rust" => import_rust(source),
        "python" => import_python(source),
        _ => unreachable!(),
    }
}
fn source(lang: &str, condition: &str) -> String {
    match lang {
        "c" => format!("#include <stdint.h>\nint64_t main(void) {{ if ({condition}) {{ return 42; }} else {{ return 7; }} }}"),
        "rust" => format!("fn main()->i64 {{ if {condition} {{ 42i64 }} else {{ 7i64 }} }}"),
        "python" => format!("def main() -> int:\n    if {condition}:\n        return 42\n    else:\n        return 7\n"),
        _ => unreachable!(),
    }
}
fn outcome(lang: &str, source: &str) -> Outcome {
    let dur = import(lang, source).unwrap();
    let module = lower(&dur).unwrap();
    execute(&module, "main", &[], 65_536, 0).unwrap().outcome
}

#[test]
fn actual_foreign_condition_precedence_and_cli() {
    let dir = temp_dir::reserve("genesis-foreign-bool-conditions");
    let cases = [
        (
            "1 < 2 && 2 != 3",
            "1i64 < 2i64 && 2i64 != 3i64",
            "1 < 2 and 2 != 3",
            42,
        ),
        (
            "1 == 2 || 3 < 4",
            "1i64 == 2i64 || 3i64 < 4i64",
            "1 == 2 or 3 < 4",
            42,
        ),
        (
            "1 == 1 || 2 == 3 && 4 < 1",
            "1i64 == 1i64 || 2i64 == 3i64 && 4i64 < 1i64",
            "1 == 1 or 2 == 3 and 4 < 1",
            42,
        ),
        (
            "(1 == 1 || 2 == 3) && 4 < 1",
            "(1i64 == 1i64 || 2i64 == 3i64) && 4i64 < 1i64",
            "(1 == 1 or 2 == 3) and 4 < 1",
            7,
        ),
        (
            "!(1 < 2 && 2 == 2)",
            "!(1i64 < 2i64 && 2i64 == 2i64)",
            "not (1 < 2 and 2 == 2)",
            7,
        ),
        ("!!(1 == 1)", "!!(1i64 == 1i64)", "not not 1 == 1", 42),
        (
            "!(1 == 2) && (2 < 3 || 4 < 0)",
            "!(1i64 == 2i64) && (2i64 < 3i64 || 4i64 < 0i64)",
            "not 1 == 2 and (2 < 3 or 4 < 0)",
            42,
        ),
        (
            "((3 & 7) == 3) && (1 == 1)",
            "((3i64 & 7i64) == 3i64) && (1i64 == 1i64)",
            "((3 & 7) == 3) and (1 == 1)",
            42,
        ),
    ];
    for (i, (c, rust, python, expected)) in cases.into_iter().enumerate() {
        for (lang, ext, condition) in [
            ("c", "c", c),
            ("rust", "rs", rust),
            ("python", "py", python),
        ] {
            let code = source(lang, condition);
            let input = dir.join(format!("case{i}-{lang}.{ext}"));
            let imported = dir.join(format!("case{i}-{lang}.dur"));
            fs::write(&input, &code).unwrap();
            let obs = Command::new(env!("CARGO_BIN_EXE_dur"))
                .arg("import-source")
                .arg(&input)
                .args(["--from", lang, "--out"])
                .arg(&imported)
                .output()
                .unwrap();
            assert!(obs.status.success(), "{code}: {obs:?}");
            let module = lower(&fs::read_to_string(imported).unwrap()).unwrap();
            assert_eq!(
                execute(&module, "main", &[], 65_536, 0).unwrap().outcome,
                Outcome::Value(expected)
            );
            // Native execution only of our fixed, fully defined fixtures.
            let trusted = dir.join(format!("native{i}_{lang}.{ext}"));
            let exe = dir.join(format!("native{i}_{lang}{}", std::env::consts::EXE_SUFFIX));
            let native=match lang {
                "c"=>format!("{}\n#include <stdio.h>\nint main(void){{printf(\"%lld\\n\",(long long)source_main());return 0;}}",code.replace("int64_t main(","int64_t source_main(")),
                "rust"=>format!("{}\nfn main() {{println!(\"{{}}\",source_main());}}",code.replace("fn main(","fn source_main(")),
                _=>format!("{code}\nprint(main())\n"),
            };
            fs::write(&trusted, native).unwrap();
            if lang != "python" {
                let compiler = if lang == "c" { "cc" } else { "rustc" };
                let built = Command::new(compiler)
                    .arg(&trusted)
                    .arg("-o")
                    .arg(&exe)
                    .output()
                    .unwrap();
                assert!(built.status.success(), "{code}: {built:?}");
            }
            let run = if lang == "python" {
                Command::new(if cfg!(windows) { "python" } else { "python3" })
                    .args(["-I", "-B"])
                    .arg(&trusted)
                    .output()
                    .unwrap()
            } else {
                Command::new(&exe).output().unwrap()
            };
            assert!(run.status.success(), "{run:?}");
            assert_eq!(
                String::from_utf8_lossy(&run.stdout).trim(),
                expected.to_string()
            );
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn short_circuit_skips_traps_and_preserves_integer_not() {
    // For C the division by zero is not executed in these defined cases.
    let c = "#include <stdint.h>\nint64_t check(int64_t x){if (x == 0 || 1/x > 0) {return 42;}else{return 7;}} int64_t main(void){return check(0);}";
    let rust = "fn main()->i64 { let x=0i64; if x == 0i64 || 1i64.checked_div(x).unwrap() > 0i64 {42i64}else{7i64} }";
    assert_eq!(outcome("c", c), Outcome::Value(42));
    assert_eq!(outcome("rust", rust), Outcome::Value(42));
    let c = c.replace("x == 0 ||", "x != 0 &&");
    let rust = rust.replace("x == 0i64 ||", "x != 0i64 &&");
    assert_eq!(outcome("c", &c), Outcome::Value(7));
    assert_eq!(outcome("rust", &rust), Outcome::Value(7));
    let rust = rust.replace("x != 0i64 &&", "x == 0i64 &&");
    match outcome("rust", &rust) {
        Outcome::Trap(t) => assert_eq!(t.kind, TrapKind::DivisionByZero),
        other => panic!("expected active RHS trap, got {other:?}"),
    }
    assert_eq!(
        outcome("rust", &source("rust", "!1i64 == -2i64 && !(2i64 < 1i64)")),
        Outcome::Value(42)
    );
}

#[test]
fn rejects_truthiness_chains_and_boolean_values() {
    for (lang, conditions) in [
        (
            "c",
            vec![
                "1 || 2 == 2",
                "1 == 1 && 2",
                "!1",
                "1 < 2 < 3",
                "(1 < 2) == (3 < 4)",
                "(1<2) & (3<4)",
                "1 << 2 == 4",
            ],
        ),
        (
            "rust",
            vec![
                "1i64 || 2i64 == 2i64",
                "1i64 == 1i64 && 2i64",
                "!true",
                "true || false",
                "1i64 < 2i64 < 3i64",
                "(1i64 < 2i64) == (3i64 < 4i64)",
                "(1i64 < 2i64) & (3i64 < 4i64)",
                "1i64 << 2i64 == 4i64",
            ],
        ),
        (
            "python",
            vec![
                "1 or 2 == 2",
                "1 == 1 and 2",
                "not 1",
                "True or False",
                "1 < 2 < 3",
                "(1 < 2) == (3 < 4)",
                "(1 < 2) & (3 < 4)",
                "1 << 2 == 4",
            ],
        ),
    ] {
        for cond in conditions {
            let bad = source(lang, cond);
            assert!(import(lang, &bad).is_err(), "accepted {bad}");
        }
    }
    for (lang, bad) in [
        ("c", "int64_t main(void){return (1 == 1) && (2 == 2);}"),
        (
            "rust",
            "fn main()->i64 { (1i64 == 1i64) && (2i64 == 2i64) }",
        ),
        (
            "python",
            "def main() -> int:\n    return (1 == 1) and (2 == 2)\n",
        ),
    ] {
        assert!(import(lang, bad).is_err(), "accepted {bad}");
    }
}
