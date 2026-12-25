#![forbid(unsafe_code)]
use durc::next::{genesis_typed::lower, genesis_typed_import_wat::import_wat};
const SOURCE: &str = include_str!("../examples/genesis/import_wat_demo.wat");
#[test]
fn flat_wat_stack_decompilation_checked_and_fail_closed() {
    let dur = import_wat(SOURCE).unwrap();
    let ir = lower(&dur).unwrap();
    assert!(ir.functions.iter().any(|f| f.name == "main"));
    assert!(dur.contains("-9223372036854775808"));
    for body in [
        "i64.const 9223372036854775807 i64.const 1 i64.add",
        "i64.const -9223372036854775808 i64.const -1 i64.rem_s",
        "i64.const -9223372036854775808 i64.const -1 i64.div_s",
        "i64.const 1 i64.const 0 i64.div_s",
        "i64.const 1 i64.const 2",
        "i64.add",
        "local.get $missing",
        "i32.const 42",
        "i64.const 18446744073709551615",
        "i64.const 42 return",
        "(i64.const 42)",
        "i64.const 42 ;; comment\n",
    ] {
        let src = format!("(module (func $main (export \"main\") (result i64) {body}))");
        assert!(import_wat(&src).is_err(), "{body}");
    }
    assert!(import_wat(&SOURCE.replace("(export \"bits\")", "(export \"other\")")).is_err());
    assert!(import_wat(&SOURCE.replace("(module", "(module (memory 1)")).is_err());
    assert!(import_wat("(module (func $main (export \"main\") (result i64) call $next) (func $next (export \"next\") (result i64) i64.const 42))").is_err());
}
