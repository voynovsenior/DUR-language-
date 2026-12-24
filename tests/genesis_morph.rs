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
    let cases = [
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
