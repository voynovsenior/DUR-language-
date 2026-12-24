use durc::next::{genesis, genesis_llvm};

#[test]
fn dangerous_llvm_instructions_are_emitted_only_in_guarded_blocks() {
    let source = include_str!("../tools/genesis/llvm/fixture-ir5.dur");
    let module = genesis::lower(source).unwrap();
    for target in ["arm64-macos", "arm64-linux", "x86_64-linux"] {
        let ir = genesis_llvm::emit(&module, target).unwrap();
        for f in &module.functions {
            let start = format!("define i32 @dur3_{}(", f.name);
            let (_, rest) = ir.split_once(&start).unwrap();
            let body = rest.split_once("\n}").unwrap().0;
            if f.name != "divi" && f.name != "remi" {
                continue;
            }
            for (pc, op) in f.ops.iter().enumerate() {
                let inst = match op {
                    genesis::Op::Div => "sdiv",
                    genesis::Op::Rem => "srem",
                    _ => continue,
                };
                assert!(body.contains(&format!("%zero{pc} = icmp eq i64 %a1, 0")));
                assert!(body.contains(&format!("%min{pc} = icmp eq i64 %a0, -9223372036854775808")));
                assert!(body.contains(&format!("%negone{pc} = icmp eq i64 %a1, -1")));
                assert!(body.contains(&format!("%badpair{pc} = and i1 %min{pc}, %negone{pc}")));
                assert!(body.contains(&format!("%baddiv{pc} = or i1 %zero{pc}, %badpair{pc}")));
                assert!(body.contains(&format!("br i1 %baddiv{pc}, label %overflow, label %ok{pc}\nok{pc}:\n  %v{pc} = {inst} i64 %a0, %a1")));
                assert!(body.contains("overflow:\n  ret i32 1"));
            }
        }
    }
}
