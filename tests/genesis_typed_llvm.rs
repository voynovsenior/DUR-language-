use durc::next::{genesis_typed, genesis_typed_llvm};

#[test]
fn typed_byte_abi_validates_bool_input_and_preserves_distinct_output_storage() {
    let source = include_str!("../tools/genesis/llvm/fixture-ir8.dur");
    let module = genesis_typed::lower(source).unwrap();
    for target in ["arm64-macos", "arm64-linux", "x86_64-linux"] {
        let ir = genesis_typed_llvm::emit(&module, target).unwrap();
        assert!(ir.contains("define i32 @dur8_flip(i8 zeroext %a0, ptr %out)"));
        assert!(ir.contains(
            "%arg_bad0 = icmp ugt i8 %a0, 1\n  br i1 %arg_bad0, label %overflow, label %arg_ok0"
        ));
        assert!(ir.contains("%barg0 = trunc i8 %a0 to i1"));
        assert!(ir.contains("xor i1 %barg0, true"));
        assert!(ir.contains("store i8 %retbyte"));
        assert!(ir.contains("store i64"));
        assert!(ir.contains("icmp eq i1"));
        assert!(ir.contains("icmp ne i1"));
        assert!(ir.contains("icmp slt i64"));
        assert!(ir.contains("call i32 @dur8_flip(i8 zeroext"));
        assert!(ir.contains("alloca i8, align 1"));
        assert!(ir.contains("load i8, ptr %callout"));
        assert!(ir.contains("alloca i64, align 8"));
        assert!(ir.contains("load i64, ptr %callout"));
        assert!(ir.contains("overflow:\n  ret i32 1"));
        assert!(!ir.contains("@dur3_"));
        assert!(!ir.contains(" nsw "));
        assert!(!ir.contains(" nuw "));
    }
    assert!(genesis_typed_llvm::emit(&module, "unknown-target").is_err());
}

#[test]
fn rejects_programmatic_type_mismatch_before_emission() {
    use genesis_typed::{Op, ScalarType};
    let module =
        genesis_typed::lower("bool flip(bool x){return !x;} int main(){return 0;}").unwrap();
    let mut bad = module.clone();
    let flip = bad.functions.iter_mut().find(|f| f.name == "flip").unwrap();
    flip.ops[0] = Op::Const(1);
    assert!(genesis_typed_llvm::emit(&bad, "x86_64-linux").is_err());
    let mut bad = module;
    let flip = bad.functions.iter_mut().find(|f| f.name == "flip").unwrap();
    flip.ret = ScalarType::Int;
    assert!(genesis_typed_llvm::emit(&bad, "arm64-macos").is_err());
}
