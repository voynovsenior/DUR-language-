use durc::next::{genesis, genesis_llvm};

#[test]
fn shift_count_guard_dominates_shift_and_signed_left_representability_check() {
    let source = include_str!("../tools/genesis/llvm/fixture-ir7.dur");
    let module = genesis::lower(source).unwrap();
    for target in ["arm64-macos", "arm64-linux", "x86_64-linux"] {
        let ir = genesis_llvm::emit(&module, target).unwrap();
        for f in &module.functions {
            let start = format!("define i32 @dur3_{}(", f.name);
            let (_, rest) = ir.split_once(&start).unwrap();
            let body = rest.split_once("\n}").unwrap().0;
            if f.name != "left_shift" && f.name != "right_shift" {
                continue;
            }
            for (pc, op) in f.ops.iter().enumerate() {
                let inst = match op {
                    genesis::Op::Shl => "shl",
                    genesis::Op::Shr => "ashr",
                    _ => continue,
                };
                assert!(body.contains(&format!("%badshift{pc} = icmp ugt i64 %a1, 63\n  br i1 %badshift{pc}, label %overflow, label %shift{pc}\nshift{pc}:\n  %v{pc} = {inst} i64 %a0, %a1")));
                if matches!(op, genesis::Op::Shl) {
                    assert!(body.contains(&format!("%back{pc} = ashr i64 %v{pc}, %a1\n  %leftoverflow{pc} = icmp ne i64 %back{pc}, %a0\n  br i1 %leftoverflow{pc}, label %overflow, label %ok{pc}\nok{pc}:")));
                }
                assert!(body.contains("overflow:\n  ret i32 1"));
                assert!(!body.contains(" nsw "));
                assert!(!body.contains(" nuw "));
            }
        }
    }
}
