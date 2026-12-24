#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::genesis::{lower, Function, Module, Op};
use durc::next::genesis_morph::emit;
use std::fs;
use std::process::Command;

fn program(ops: Vec<Op>) -> Module {
    Module {
        functions: vec![Function {
            name: "main".into(),
            params: vec![],
            ops,
            span: (0, 1),
        }],
    }
}

#[test]
fn bad_ir_and_unknown_targets_do_not_produce_exports() {
    for target in ["rust", "c"] {
        for ops in [
            vec![],
            vec![Op::Arg(0)],
            vec![Op::Mul],
            vec![Op::Const(1), Op::Const(2)],
        ] {
            assert!(emit(&program(ops), target).is_err());
        }
    }
    assert!(emit(&program(vec![Op::Const(0)]), "python").is_err());
}

#[test]
fn compile_and_execute_both_editable_exports() {
    let dir = temp_dir::reserve("genesis-morph-source");
    let regular =
        lower("int square(int x) { return x * x; } int main() { return -((3 - 10) * 6); }")
            .unwrap();
    let mut cases = vec![
        (regular, Some(42)),
        (lower("int square(int x) { return x * x; } int main() { return square(7); }").unwrap(), Some(49)),
        (lower("int delta(int a, int b) { return a - b; } int main() { int left = square(7); int right = delta(10, 3); return delta(left, right); } int square(int x) { return x * x; }").unwrap(), Some(42)),
        (lower("int main() { int unused = explode(9223372036854775807); return 42; } int explode(int x) { return x + 1; }").unwrap(), None),
        (lower("int main() { int unused = 9223372036854775807 + 1; return 42; }").unwrap(), None),
        (lower("int main() { return earlier(20, later(3)); } int earlier(int x, int y) { return x - y; } int later(int x) { return x * x; }").unwrap(), Some(11)),
        (lower("int main() { return pick(1, explode(9223372036854775807)); } int pick(int a, int b) { return a; } int explode(int x) { return x + 1; }").unwrap(), None),
        (lower("int main() { int x = one(); return twice(x); } int one() { return 7; } int twice(int x) { return x + x; }").unwrap(), Some(14)),
        (
            program(vec![Op::Const(i64::MAX), Op::Const(1), Op::Add]),
            None,
        ),
        (
            program(vec![Op::Const(i64::MIN), Op::Const(1), Op::Sub]),
            None,
        ),
        (
            program(vec![Op::Const(i64::MIN), Op::Const(-1), Op::Mul]),
            None,
        ),
        (program(vec![Op::Const(i64::MIN), Op::Neg]), None),
        (
            program(vec![Op::Const(i64::MIN), Op::Const(1), Op::Mul]),
            Some(i64::MIN),
        ),
    ];
    // Both positive/negative outcomes for every signed comparison.
    for (rel, expected) in [
        ("==", false),
        ("!=", true),
        ("<", true),
        ("<=", true),
        (">", false),
        (">=", false),
    ] {
        for (lhs, rhs, chosen) in [
            (-7, 3, expected),
            (-7, -7, matches!(rel, "==" | "<=" | ">=")),
            (
                3,
                -7,
                match rel {
                    "==" => false,
                    "!=" => true,
                    "<" | "<=" => false,
                    _ => true,
                },
            ),
        ] {
            let code = format!(
                "int main() {{ if ({lhs} {rel} {rhs}) {{ return 11; }} else {{ return 22; }} }}"
            );
            cases.push((lower(&code).unwrap(), Some(if chosen { 11 } else { 22 })));
        }
    }
    for (src, expected) in [
        ("int main() { if (1 == 1) { return 49; } else { return 9223372036854775807 + 1; } }", Some(49)),
        ("int main() { if (0 != 0) { return 9223372036854775807 + 1; } else { return 42; } }", Some(42)),
        ("int main() { if (9223372036854775807 + 1 < 0) { return 1; } else { return 0; } }", None),
        ("int main() { int shared = -7; if (shared < 0) { return square(shared); } else { return 0; } } int square(int x) { return x * x; }", Some(49)),
        ("int main() { if (1 <= 1) { return explode(9223372036854775807); } else { return 0; } } int explode(int x) { return x + 1; }", None),
        ("int main() { if (1 < 1) { return explode(9223372036854775807); } else { return 77; } } int explode(int x) { return x + 1; }", Some(77)),
    ] { cases.push((lower(src).unwrap(), expected)); }
    for (module, expected) in cases {
        for (target, ext, compiler, flags) in [
            (
                "c",
                "c",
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
                ][..],
            ),
            (
                "rust",
                "rs",
                "rustc",
                &["--edition=2021", "-C", "opt-level=2", "-Dwarnings"][..],
            ),
        ] {
            let code = emit(&module, target).unwrap();
            let src = dir.join(format!("sample.{ext}"));
            let exe = dir.join("sample");
            fs::write(&src, code).unwrap();
            let comp = Command::new(compiler)
                .args(flags)
                .arg(&src)
                .arg("-o")
                .arg(&exe)
                .output()
                .unwrap();
            assert!(
                comp.status.success(),
                "{target}: {}",
                String::from_utf8_lossy(&comp.stderr)
            );
            let run = Command::new(&exe).output().unwrap();
            match expected {
                Some(n) => {
                    assert!(run.status.success(), "{run:?}");
                    assert_eq!(String::from_utf8_lossy(&run.stdout), format!("{n}\n"));
                    assert!(run.stderr.is_empty());
                }
                None => {
                    assert_eq!(run.status.code(), Some(1));
                    assert!(run.stdout.is_empty());
                    assert_eq!(run.stderr, b"DUR: arithmetic trap: overflow\n");
                }
            }
        }
    }
    fs::remove_dir_all(dir).unwrap();
}
