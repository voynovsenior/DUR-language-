#![forbid(unsafe_code)]
use durc::next::{
    genesis::{lower, Op},
    genesis_import_rust::import_rust,
    genesis_vm::{execute, Outcome, TrapKind},
};

fn eval(source: &str) -> Outcome {
    let dur = import_rust(source).unwrap();
    let module = lower(&dur).unwrap();
    execute(&module, "main", &[], 65_536, 0).unwrap().outcome
}

#[test]
fn explicit_checked_rust_constructs_import_and_execute() {
    for (rust, expected) in [
        ("fn main()->i64 { 7i64.checked_mul(6i64).unwrap() }", 42),
        ("pub fn main()->i64 { let a:i64 = -7i64; a.checked_neg().unwrap() }", 7),
        ("fn main()->i64 { square(7i64) } fn square(x:i64)->i64 { x.checked_mul(x).unwrap() }", 49),
        ("fn main()->i64 { let a = 10i64; let b = helper(a, 3i64); return b; } fn helper(a:i64,b:i64)->i64 { a.checked_sub(b).unwrap() }", 7),
        ("fn main()->i64 { let x = -7i64; if x < 0i64 { x.checked_mul(x).unwrap() } else { 0i64 } }", 49),
        ("fn main()->i64 { if 1i64 == 1i64 { 42i64 } else { 9223372036854775807i64.checked_add(1i64).unwrap() } }", 42),
        ("fn main()->i64 { (-7i64).checked_mul(6i64).unwrap().checked_neg().unwrap() }", 42),
        ("fn main()->i64 { -9223372036854775808i64 }", i64::MIN),
        ("fn main()->i64 { if 2i64 >= 1i64 { return 7i64; } else { return 8i64; } }", 7),
        ("// ordinary comments are discarded\n fn main()->i64 { two(1i64,2i64,) } fn two(a:i64,b:i64,)->i64 { a.checked_add(b).unwrap() }", 3),
    ] {
        assert_eq!(eval(rust), Outcome::Value(expected), "{rust}");
    }
    for rust in [
        "fn main()->i64 { 9223372036854775807i64.checked_add(1i64).unwrap() }",
        "fn main()->i64 { (-9223372036854775808i64).checked_neg().unwrap() }",
        "fn main()->i64 { let x = 9223372036854775807i64.checked_add(1i64).unwrap(); 7i64 }",
        "fn main()->i64 { if 9223372036854775807i64.checked_add(1i64).unwrap() < 0i64 { 1i64 } else { 2i64 } }",
    ] {
        match eval(rust) {
            Outcome::Trap(trap) => assert_eq!(trap.kind, TrapKind::Overflow),
            actual => panic!("{rust}: expected overflow trap, got {actual:?}"),
        }
    }
    let recovered = import_rust("fn main()->i64 { 7i64.checked_mul(6i64).unwrap() }").unwrap();
    assert!(recovered.contains("7 * 6"), "{recovered}");
    assert_eq!(
        lower(&recovered).unwrap().functions[0].ops,
        [Op::Const(7), Op::Const(6), Op::Mul]
    );
}

#[test]
fn unsupported_rust_does_not_get_silently_translated() {
    for bad in [
        "fn main()->i64 { 7i64 + 6i64 }",
        "fn main()->i64 { 7i64 * 6i64 }",
        "fn main()->i64 { 7i64 - 6i64 }",
        "fn main()->i64 { -7i64.checked_neg().unwrap() }",
        "fn main()->i64 { 7.checked_mul(6).unwrap() }",
        "fn main()->i64 { 7i64.wrapping_add(2i64) }",
        "fn main()->i64 { 7i64.checked_add(6i64).expect(\"msg\") }",
        "fn main()->i64 { 7i64.checked_add(6i64) }",
        "fn main()->i32 { 7i32 }",
        "fn main()->i64 { let mut x = 7i64; x }",
        "fn main()->i64 { let x = 7i64; let x = 8i64; x }",
        "fn main()->i64 { let f = 7i64; f } fn f()->i64 { 6i64 }",
        "fn main()->i64 { if true { 1i64 } else { 2i64 } }",
        "fn main()->i64 { println!(\"hi\"); 7i64 }",
        "use std::io; fn main()->i64 { 7i64 }",
        "unsafe fn main()->i64 { 7i64 }",
        "fn main()->i64 { std::process::exit(1i64) }",
        "fn main()->i64 { foo(1i64) }",
        "fn main()->i64 { main() }",
        "fn main()->i64 { 9223372036854775808i64 }",
        "fn main()->i64 { -9223372036854775809i64 }",
        "fn main()->i64 { 1i64 /* block comment */ }",
        "fn main()->i64 { return 7i64 }",
        "fn main()->i64 { 7i64; }",
        "fn main()->i64 { let x = 7i64; x.checked_add(2i64).unwrap(3i64) }",
        "fn main()->i64 { 7i64 } fn main()->i64 { 8i64 }",
    ] {
        assert!(import_rust(bad).is_err(), "accepted {bad}");
    }
    let deep = format!(
        "fn main()->i64 {{ {}1i64{} }}",
        "(".repeat(80),
        ")".repeat(80)
    );
    assert!(import_rust(&deep).is_err());
    let expanded = format!(
        "fn main()->i64 {{ 1i64{} }}",
        ".checked_neg().unwrap()".repeat(26)
    );
    assert!(import_rust(&expanded)
        .unwrap_err()
        .contains("translated expression nesting"));
    let oversized = " ".repeat(65_537);
    assert!(import_rust(&oversized).is_err());
}
