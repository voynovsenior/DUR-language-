use durc::next::{genesis, genesis_llvm};

#[test]
fn nested_branches_define_each_false_label_once_in_its_own_function() {
    let source = include_str!("../tools/genesis/llvm/fixture-ir4.dur");
    let module = genesis::lower(source).unwrap();
    for target in ["arm64-macos", "arm64-linux", "x86_64-linux"] {
        let ir = genesis_llvm::emit(&module, target).unwrap();
        for f in &module.functions {
            let start = format!("define i32 @dur3_{}(", f.name);
            let (_, rest) = ir.split_once(&start).unwrap();
            let body = rest.split_once("\n}").unwrap().0;
            let mut n = 0;
            for (pc, op) in f.ops.iter().enumerate() {
                if let genesis::Op::BranchFalse(dest) = op {
                    n += 1;
                    assert!(
                        body.contains(&format!("label %then{pc}, label %else{dest}\nthen{pc}:"))
                    );
                    let label = format!("else{dest}:");
                    assert_eq!(body.lines().filter(|l| *l == label).count(), 1);
                }
            }
            if f.name == "tree" {
                assert_eq!(n, 3);
                assert_eq!(body.matches("ret i32 0").count(), 4);
                assert_eq!(body.matches("ret i32 1").count(), 1);
            }
        }
    }
}
