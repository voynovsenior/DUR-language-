use durc::next::{
    genesis::{decode, lower},
    genesis_import_c::import_c,
    genesis_import_rust::import_rust,
    genesis_recover::recover,
    genesis_vm::{execute, Outcome, TrapKind},
};

#[test]
fn metadata_free_sources_roundtrip_both_arms_lazily() {
    let c = "int64_t f(int64_t x){const int64_t k=x; if(k<0){if(k < -1){return -k;}else{return 2;}}else{if(k==0){return 3;}else{return k+4;}}} int64_t main(){return f(0);}";
    let rust = "fn f(x:i64)->i64 {let k=x;if k < 0i64 {if k < -1i64 {k.checked_neg().unwrap()}else{return 2i64;}}else{if k == 0i64 {3i64}else{k.checked_add(4i64).unwrap()}}} fn main()->i64 {f(0i64)}";
    let mut previous = None;
    for dur in [import_c(c).unwrap(), import_rust(rust).unwrap()] {
        let wire = lower(&dur).unwrap().encode();
        assert!(wire.starts_with("DURIR 4 "));
        let module = decode(&wire).unwrap();
        let recovered = recover(&module).unwrap();
        let rebuilt = lower(&recovered).unwrap();
        for (old, new) in module.functions.iter().zip(&rebuilt.functions) {
            assert_eq!(old.ops, new.ops);
        }
        assert_eq!(recover(&rebuilt).unwrap(), recovered);
        if let Some(ref expected) = previous {
            assert_eq!(expected, &recovered);
        }
        previous = Some(recovered);
        for (arg, want) in [(-9, 9), (-1, 2), (0, 3), (5, 9)] {
            assert_eq!(
                execute(&module, "f", &[arg], 1000, 0).unwrap().outcome,
                Outcome::Value(want)
            );
        }
        for arg in [i64::MIN, i64::MAX] {
            match execute(&module, "f", &[arg], 1000, 0).unwrap().outcome {
                Outcome::Trap(t) => assert_eq!(t.kind, TrapKind::Overflow),
                other => panic!("missing checked overflow trap: {other:?}"),
            }
        }
    }
}

#[test]
fn admission_bounds_terminal_paths_not_total_nodes() {
    for depth in [16, 17] {
        let mut c = "return 7;".to_string();
        let mut r = "7i64".to_string();
        for i in 0..depth {
            if i % 2 == 0 {
                c = format!("if(0==0){{{c}}}else{{return 4;}}");
                r = format!("if 0i64==0i64 {{{r}}}else{{4i64}}");
            } else {
                c = format!("if(0!=0){{return 4;}}else{{{c}}}");
                r = format!("if 0i64!=0i64 {{4i64}}else{{{r}}}");
            }
        }
        for res in [
            import_c(&format!("int64_t main(){{{c}}}")),
            import_rust(&format!("fn main()->i64 {{{r}}}")),
        ] {
            if depth == 17 {
                assert!(res.is_err());
                continue;
            }
            let m = lower(&res.unwrap()).unwrap();
            assert!(recover(&m).is_ok());
            assert_eq!(
                execute(&m, "main", &[], 1000, 0).unwrap().outcome,
                Outcome::Value(7)
            );
        }
    }
}

#[test]
fn nested_unsupported_constructs_never_admitted() {
    for body in [
        "int64_t x=3;return x;",
        "return 3;return 4;",
        "if(1<2){return 3;}",
    ] {
        assert!(import_c(&format!(
            "int64_t main(){{if(1<2){{if(2<3){{{body}}}else{{return 1;}}}}else{{return 4;}}}}"
        ))
        .is_err());
    }
    for body in [
        "let x=3i64;x",
        "return 3i64;4i64",
        "if 1i64<2i64 {3i64}",
        "x+1i64",
    ] {
        assert!(import_rust(&format!(
            "fn main()->i64{{let x=0i64;if x<2i64{{if x<3i64{{{body}}}else{{1i64}}}}else{{4i64}}}}"
        ))
        .is_err());
    }
}
