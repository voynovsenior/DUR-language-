#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::{
    genesis::{lower, Op},
    genesis_import_c::import_c,
    genesis_import_python::import_python,
    genesis_import_rust::import_rust,
    genesis_vm::{execute, Outcome, TrapKind},
};
use std::fs;
use std::process::Command;

fn run(dur: &str) -> Outcome {
    execute(&lower(dur).unwrap(), "main", &[], 65_536, 0)
        .unwrap()
        .outcome
}
fn imported(lang: &str, input: &str) -> Result<String, String> {
    match lang {
        "rust" => import_rust(input),
        "python" => import_python(input),
        _ => unreachable!(),
    }
}
fn source(lang: &str, condition: &str) -> String {
    match lang {
        "rust" => format!("fn main()->i64 {{ if {condition} {{42i64}} else {{7i64}} }}"),
        "python" => format!("def main() -> int:\n    if {condition}:\n        return 42\n    else:\n        return 7\n"),
        _ => unreachable!(),
    }
}

#[test]
fn literal_conditions_match_actual_rust_and_python() {
    let dir = temp_dir::reserve("genesis-foreign-bool-literal");
    for (i, (rust, python, expected)) in [
        ("true", "True", 42),
        ("false", "False", 7),
        ("!true", "not True", 7),
        ("!!false", "not not False", 7),
        ("!(false)", "not (False)", 42),
        ("((true))", "((True))", 42),
        ("false || true && false", "False or True and False", 7),
        ("(false || true) && true", "(False or True) and True", 42),
        (
            "!false && (1i64 < 2i64 || false)",
            "not False and (1 < 2 or False)",
            42,
        ),
        ("!1i64 == -2i64 && true", "~1 == -2 and True", 42),
        ("false && 1i64 == 1i64", "False and 1 == 1", 7),
        ("!(true && !false)", "not (True and not False)", 7),
    ]
    .into_iter()
    .enumerate()
    {
        for (lang, ext, cond) in [("rust", "rs", rust), ("python", "py", python)] {
            let code = source(lang, cond);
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
            let dur = fs::read_to_string(&output).unwrap();
            assert_eq!(dur, imported(lang, &code).unwrap());
            assert_eq!(run(&dur), Outcome::Value(expected));
            // Trusted constant-only source fixtures, not arbitrary importer input.
            let trusted = dir.join(format!("native{i}_{lang}.{ext}"));
            if lang == "rust" {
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
                let result = Command::new(&exe).output().unwrap();
                assert!(result.status.success(), "{result:?}");
                assert_eq!(
                    String::from_utf8_lossy(&result.stdout).trim(),
                    expected.to_string()
                );
            } else {
                fs::write(&trusted, format!("{code}\nprint(main())\n")).unwrap();
                let result = Command::new(if cfg!(windows) { "python" } else { "python3" })
                    .args(["-I", "-B"])
                    .arg(&trusted)
                    .output()
                    .unwrap();
                assert!(result.status.success(), "{result:?}");
                assert_eq!(
                    String::from_utf8_lossy(&result.stdout).trim(),
                    expected.to_string()
                );
            }
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn short_circuit_literals_do_not_erase_left_traps() {
    for (cond, expected) in [
        ("true || 1i64.checked_div(0i64).unwrap() > 0i64", Some(42)),
        ("false && 1i64.checked_div(0i64).unwrap() > 0i64", Some(7)),
        ("false || 1i64.checked_div(0i64).unwrap() > 0i64", None),
        ("true && 1i64.checked_div(0i64).unwrap() > 0i64", None),
        ("1i64.checked_div(0i64).unwrap() > 0i64 || true", None),
        ("1i64.checked_div(0i64).unwrap() > 0i64 && false", None),
    ] {
        let dur = import_rust(&source("rust", cond)).unwrap();
        let obs = run(&dur);
        match (expected, obs) {
            (Some(want), Outcome::Value(got)) => assert_eq!(got, want),
            (None, Outcome::Trap(t)) => assert_eq!(t.kind, TrapKind::DivisionByZero),
            (expected, other) => panic!("{cond}: {expected:?} {other:?}"),
        }
    }
    for (literal, constant) in [("true", 0), ("false", 1)] {
        let module = lower(&import_rust(&source("rust", literal)).unwrap()).unwrap();
        assert_eq!(
            &module.functions[0].ops[..3],
            &[Op::Const(0), Op::Const(constant), Op::Eq]
        );
        assert!(module.encode().starts_with("DURIR 3 i64-checked"));
    }
}

#[test]
fn literals_stay_out_of_integer_and_c_truthiness_domains() {
    for (lang, conditions) in [
        (
            "rust",
            vec![
                "true == false",
                "true && 1i64",
                "1i64 || false",
                "true & false",
                "1i64 < true",
                "!(1i64)",
                "true || (1i64 < 2i64 < 3i64)",
            ],
        ),
        (
            "python",
            vec![
                "True == False",
                "True and 1",
                "1 or False",
                "True & False",
                "1 < True",
                "not 1",
                "True or (1 < 2 < 3)",
            ],
        ),
    ] {
        for cond in conditions {
            let code = source(lang, cond);
            assert!(imported(lang, &code).is_err(), "accepted {code}");
        }
    }
    for (lang,code) in [
        ("rust","fn main()->i64 { true }"),
        ("rust","fn main()->i64 { let x:i64 = false; x }"),
        ("rust","fn main()->i64 { if true { true } else { false } }"),
        ("python","def main() -> int:\n    return True\n"),
        ("python","def main() -> int:\n    x: int = False\n    return x\n"),
        ("python","def main() -> int:\n    if True:\n        return True\n    else:\n        return False\n"),
    ] {
        assert!(imported(lang,code).is_err(),"accepted {code}");
    }
    for cond in [
        "true",
        "false",
        "true || false",
        "!true",
        "1",
        "0",
        "1 && 2",
    ] {
        let code = format!(
            "#include <stdint.h>\nint64_t main(void) {{if ({cond}){{return 1;}}else{{return 0;}}}}"
        );
        assert!(import_c(&code).is_err(), "accepted {code}");
    }
    assert!(import_c(
        "#include <stdbool.h>\nint64_t main(void){if(true){return 1;}else{return 0;}}"
    )
    .is_err());
    // DUR already reserves these spellings; the prior C importer rejected
    // such declarations at frontend admission. Preserve that fail-closed boundary.
    assert!(import_c("int64_t main(void){int64_t true=2;int64_t false=1;if(true>false){return 42;}else{return 7;}}").is_err());
}
