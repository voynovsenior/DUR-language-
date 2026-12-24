use durc::next::{genesis, genesis_llvm};

#[test]
fn bitwise_operations_use_plain_total_i64_llvm() {
    let source = include_str!("../tools/genesis/llvm/fixture-ir6.dur");
    let module = genesis::lower(source).unwrap();
    for target in ["arm64-macos", "arm64-linux", "x86_64-linux"] {
        let ir = genesis_llvm::emit(&module, target).unwrap();
        for (f, expected) in [
            ("band", "and i64 %a0, %a1"),
            ("bor", "or i64 %a0, %a1"),
            ("bxor", "xor i64 %a0, %a1"),
            ("bnot", "xor i64 -1, %a0"),
        ] {
            let start = format!("define i32 @dur3_{f}(");
            let (_, rest) = ir.split_once(&start).unwrap();
            let body = rest.split_once("\n}").unwrap().0;
            assert!(body.contains(expected));
            assert!(!body.contains("overflow:"));
            assert!(!body.contains("br i1"));
            assert!(body.contains("ret i32 0"));
        }
        let (_, mixed) = ir.split_once("define i32 @dur3_mixed(").unwrap();
        let body = mixed.split_once("\n}").unwrap().0;
        assert!(body.contains("llvm.sadd.with.overflow.i64"));
        assert!(body.contains("overflow:\n  ret i32 1"));
    }
}
