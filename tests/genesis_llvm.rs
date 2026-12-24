use durc::next::{genesis, genesis_llvm};

#[test]
fn targets_and_overflow_contract() {
    let m = genesis::lower("int main() { return (2 + 3) * -4 - 5; }").unwrap();
    for target in ["arm64-macos", "arm64-linux", "x86_64-linux"] {
        let ir = genesis_llvm::emit(&m, target).unwrap();
        assert!(ir.contains(genesis_llvm::triple(target).unwrap()));
        assert!(ir.contains("define i32 @dur3_main(ptr %out)"));
        assert!(ir.contains("br i1"));
        assert!(ir.contains("overflow:\n  ret i32 1"));
        assert!(!ir.contains(" nsw "));
    }
    assert!(genesis_llvm::emit(&m, "unknown").is_err());
}

#[test]
fn rejects_malformed_even_from_programmatic_ir() {
    let m = genesis::lower("int main() { return 7; }").unwrap();
    for ops in [
        vec![],
        vec![genesis::Op::Arg(9)],
        vec![genesis::Op::Add],
        vec![genesis::Op::Const(1), genesis::Op::Const(2)],
    ] {
        let mut bad = m.clone();
        bad.functions[0].ops = ops;
        assert!(genesis_llvm::emit(&bad, "arm64-macos").is_err());
    }
    let mut bad = m;
    bad.functions[0].name.push('\n');
    assert!(genesis_llvm::emit(&bad, "arm64-macos").is_err());
}

#[test]
fn initialized_locals_and_checked_calls() {
    let source = include_str!("../tools/genesis/llvm/fixture-ir2.dur");
    let module = genesis::lower(source).unwrap();
    let ir = genesis_llvm::emit(&module, "arm64-macos").unwrap();
    assert!(ir.contains("call i32 @dur3_square("));
    assert!(ir.contains("alloca i64, align 8"));
    assert!(ir.contains("icmp ne i32"));
    assert!(ir.contains("load i64, ptr %callout"));
    assert!(ir.contains("overflow:\n  ret i32 1"));
}

#[test]
fn signed_lazy_conditional_returns() {
    let source = include_str!("../tools/genesis/llvm/fixture-ir3.dur");
    let module = genesis::lower(source).unwrap();
    let ir = genesis_llvm::emit(&module, "arm64-macos").unwrap();
    for pred in ["eq", "ne", "slt", "sle", "sgt", "sge"] {
        assert!(ir.contains(&format!("icmp {pred} i64")));
    }
    assert!(ir.contains("label %then"));
    assert!(ir.contains("label %else"));
}
