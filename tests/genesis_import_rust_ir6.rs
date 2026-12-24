#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::{
    genesis::{lower, Op},
    genesis_import_rust::import_rust,
    genesis_vm::{execute, Outcome, TrapKind},
};
use std::fs;
use std::process::Command;

#[test]
fn rust_bitwise_precedence_matches_compiled_fixtures() {
    let dir = temp_dir::reserve("genesis-rust-import-ir6");
    for (i, (body, expected)) in [
        ("!0i64", -1),
        ("!-1i64", 0),
        ("!9223372036854775807i64", i64::MIN),
        ("!-9223372036854775808i64", i64::MAX),
        ("!!7i64", 7),
        ("-7i64 & 3i64", 1),
        ("-7i64 | 3i64", -5),
        ("-7i64 ^ 3i64", -6),
        ("7i64 | 3i64 ^ 1i64 & 2i64", 7),
        ("1i64 | 2i64 ^ 3i64", 1),
        ("4i64 ^ 3i64 & 5i64", 5),
        ("!5i64.checked_neg().unwrap()", 4),
        ("(!5i64).checked_neg().unwrap()", 6),
        ("!5i64 & 7i64", 2),
        (
            "let x: i64 = 12i64 & 10i64; if x | 3i64 == 11i64 { x ^ 1i64 } else { 42i64 }",
            9,
        ),
        ("if 2i64 != 3i64 { 7i64 ^ 1i64 } else { !0i64 }", 6),
    ]
    .into_iter()
    .enumerate()
    {
        let rust = format!("fn main()->i64 {{ {body} }}");
        let input = dir.join(format!("case{i}.rs"));
        let output = dir.join(format!("case{i}.dur"));
        fs::write(&input, &rust).unwrap();
        let invocation = Command::new(env!("CARGO_BIN_EXE_dur"))
            .arg("import-source")
            .arg(&input)
            .args(["--from", "rust", "--out"])
            .arg(&output)
            .output()
            .unwrap();
        assert!(invocation.status.success(), "{rust}: {invocation:?}");
        let m = lower(&fs::read_to_string(&output).unwrap()).unwrap();
        assert!(m.encode().starts_with("DURIR 6 i64-checked"));
        assert_eq!(
            execute(&m, "main", &[], 65_536, 0).unwrap().outcome,
            Outcome::Value(expected)
        );
        // Compare independent native Rust computations. The imported source
        // main returns i64, not a hosted Rust entrypoint, so wrap for printing.
        let wrapper = dir.join(format!("native{i}.rs"));
        fs::write(&wrapper,format!("fn source_main()->i64 {{ {body} }}\nfn main() {{ println!(\"{{}}\", source_main()); }}")).unwrap();
        let exe = dir.join(format!("native{i}{}", std::env::consts::EXE_SUFFIX));
        let built = Command::new("rustc")
            .args(["--edition=2021", "-C", "opt-level=2"])
            .arg(&wrapper)
            .arg("-o")
            .arg(&exe)
            .output()
            .unwrap();
        assert!(built.status.success(), "{body}: {built:?}");
        let obs = Command::new(&exe).output().unwrap();
        assert!(obs.status.success(), "{obs:?}");
        assert_eq!(
            String::from_utf8_lossy(&obs.stdout).trim(),
            expected.to_string()
        );
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn exact_bitwise_operations_and_traps() {
    let m = lower(&import_rust("fn main()->i64 { !5i64 & 7i64 ^ 3i64 | 1i64 }").unwrap()).unwrap();
    assert_eq!(
        m.functions[0].ops,
        [
            Op::Const(5),
            Op::BitNot,
            Op::Const(7),
            Op::BitAnd,
            Op::Const(3),
            Op::BitXor,
            Op::Const(1),
            Op::BitOr,
        ]
    );
    for (source,kind) in [
        ("fn main()->i64 { 0i64 & 1i64.checked_div(0i64).unwrap() }",TrapKind::DivisionByZero),
        ("fn main()->i64 { !9223372036854775807i64.checked_add(1i64).unwrap() }",TrapKind::Overflow),
        ("fn main()->i64 { 9223372036854775807i64.checked_add(1i64).unwrap() | 1i64.checked_div(0i64).unwrap() }",TrapKind::Overflow),
    ] {
        let m = lower(&import_rust(source).unwrap()).unwrap();
        match execute(&m,"main",&[],65_536,0).unwrap().outcome {
            Outcome::Trap(t) => assert_eq!(t.kind,kind),
            other => panic!("expected trap: {other:?}"),
        }
    }
}

#[test]
fn rejects_unsupported_operators_types_and_bounds() {
    for expr in [
        "1i64 && 2i64",
        "1i64 || 2i64",
        "1i64 << 1i64",
        "1i64 >> 1i64",
        "1i64 & 2i32",
        "1i64 | 2u64",
        "1i64 ^ 2",
        "true & false",
        "!true",
        "!(1i64 < 2i64)",
        "&1i64",
        "|x| x",
        "*x",
        "1i64 &= 2i64",
        "1i64 |= 2i64",
        "1i64 ^= 2i64",
        "1i64 + 2i64 & 3i64",
        "1i64 | 2i64.checked_add(3i64)",
        "!i64::MAX",
        "~1i64",
        "1i64 < 2i64 | 3i64",
        "1i64 & unknown",
    ] {
        assert!(
            import_rust(&format!("fn main()->i64 {{ {expr} }}")).is_err(),
            "accepted {expr}"
        );
    }
    for source in [
        "fn main()->i64 { let x: bool = true; !x }",
        "fn main()->i64 { let x: u64 = 1u64; !x }",
        "fn main()->i64 { let x=1i64; x |= 2i64; x }",
        "fn main()->i64 { let x=1i64; if x == 0i64 || x == 1i64 { 0i64 } else { 1i64 } }",
    ] {
        assert!(import_rust(source).is_err(), "accepted {source}");
    }
    for expr in ["!".repeat(33) + "0i64", "1i64 | ".repeat(80) + "1i64"] {
        assert!(import_rust(&format!("fn main()->i64 {{ {expr} }}")).is_err());
    }
}
