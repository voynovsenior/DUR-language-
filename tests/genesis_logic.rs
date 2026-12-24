use durc::next::genesis::{decode, lower, Op};
use durc::next::genesis_shield::plan;
use durc::next::genesis_vm::{execute, Outcome, TrapKind};

#[test]
fn exact_and_tree_and_not_source_span() {
    let source = "int main(){if(1<2&&3<4){return 11;}else{return 22;}}";
    let m = lower(source).unwrap();
    assert!(m.encode().starts_with("DURIR 4 i64-checked\n"));
    assert_eq!(
        m.functions[0].ops,
        [
            Op::Const(1),
            Op::Const(2),
            Op::Lt,
            Op::BranchFalse(12),
            Op::Const(3),
            Op::Const(4),
            Op::Lt,
            Op::BranchFalse(10),
            Op::Const(11),
            Op::Ret,
            Op::Const(22),
            Op::Ret,
            Op::Const(22),
            Op::Ret,
        ]
    );
    assert_eq!(decode(&m.encode()).unwrap(), m);
    let source = "int main(){if(!(1<2)){return 4;}else{return 500;}}";
    let m = lower(source).unwrap();
    assert!(m.encode().starts_with("DURIR 3 i64-checked\n"));
    assert_eq!(
        m.functions[0].ops,
        [
            Op::Const(1),
            Op::Const(2),
            Op::Lt,
            Op::BranchFalse(6),
            Op::Const(500),
            Op::Ret,
            Op::Const(4),
            Op::Ret
        ]
    );
    let (a, b) = m.functions[0].span;
    assert_eq!(
        &source[a as usize..b as usize],
        "!(1<2)){return 4;}else{return 500"
    );
    assert_eq!(
        execute(&m, "main", &[], 6, 0).unwrap().outcome,
        Outcome::Value(500)
    );
    assert_eq!(lower(source).unwrap().encode(), m.encode());
}

#[test]
fn logical_precedence_and_all_truth_paths() {
    let source="int f(int a,int b,int c,int d){if(!(a<0 && b>=0) || c==d && !(d==0)){return 1;}else{return 0;}} int main(){return f(0,0,0,0);}";
    let m = lower(source).unwrap();
    for a in [-1, 0, 1] {
        for b in [-1, 0, 1] {
            for c in [-1, 0, 1] {
                for d in [-1, 0, 1] {
                    let report = execute(&m, "f", &[a, b, c, d], 100, 100).unwrap();
                    let expected = (!(a < 0 && b >= 0) || c == d && d != 0) as i64;
                    assert_eq!(report.outcome, Outcome::Value(expected));
                }
            }
        }
    }
}

#[test]
fn short_circuit_traps_fuel_and_nested_terminal_continuations() {
    let m=lower("int f(int x){if(x!=0&&1/x>0){return 3;}else{return 7;}} int g(int x){if(x==0||1/x>0){return 9;}else{return 8;}} int main(){return f(0);}").unwrap();
    for (name, expected) in [("f", 7), ("g", 9)] {
        let r = execute(&m, name, &[0], 6, 100).unwrap();
        assert_eq!(r.outcome, Outcome::Value(expected));
        assert_eq!(r.fuel_used, 6);
        assert!(!r.trace.iter().any(|e| e.op == Op::Div));
        let Outcome::Trap(t) = execute(&m, name, &[0], 5, 0).unwrap().outcome else {
            panic!()
        };
        assert_eq!(t.kind, TrapKind::FuelExhausted);
    }
    let m=lower("int f(int x){if(x==0&&1/x>0){return 3;}else{return 7;}} int g(int x){if(x!=0||1/x>0){return 9;}else{return 8;}} int main(){return f(0);}").unwrap();
    for name in ["f", "g"] {
        let r = execute(&m, name, &[0], 7, 100).unwrap();
        let Outcome::Trap(t) = r.outcome else {
            panic!()
        };
        assert_eq!(t.kind, TrapKind::DivisionByZero);
        assert_eq!(r.fuel_used, 7);
    }

    // NOT swaps continuations, not evaluation order. Both alternatives
    // have real nested ifs and a checked shift in one exclusive arm.
    let m=lower("int f(int x){if(!(x==0||1/x>0)){if(x<0){return -1<<63;}else{return 1<<64;}}else{if(x==0){return 6;}else{return 8;}}} int main(){return f(0);}").unwrap();
    assert!(m.encode().starts_with("DURIR 7 "));
    for (x, v) in [(0, 6), (-1, i64::MIN), (1, 8)] {
        let r = execute(&m, "f", &[x], 100, 100).unwrap();
        assert_eq!(r.outcome, Outcome::Value(v));
        assert!(r.fuel_used <= plan(&m, "f").unwrap().max_fuel);
    }
    let Outcome::Trap(t) = execute(&m, "f", &[2], 100, 0).unwrap().outcome else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::InvalidShift);
}

#[test]
fn bounded_expansion_and_boolean_values_stay_unsupported() {
    let chain = |n: usize| {
        let cond = std::iter::repeat_n("x==0", n)
            .collect::<Vec<_>>()
            .join(" && ");
        format!(
            "int f(int x){{if({cond}){{return 1;}}else{{return 2;}}}} int main(){{return f(0);}}"
        )
    };
    assert!(lower(&chain(16)).is_ok());
    assert!(lower(&chain(17)).is_err());
    let cond = std::iter::repeat_n("(x==0||x==1)", 6)
        .collect::<Vec<_>>()
        .join("&&");
    let small = format!(
        "int f(int x){{if({cond}){{return 1;}}else{{return 2;}}}} int main(){{return f(0);}}"
    );
    assert!(lower(&small).is_ok());
    let heavy = std::iter::repeat_n("1", 40).collect::<Vec<_>>().join("+");
    let big=format!("int f(int x){{if({cond}){{return {heavy};}}else{{return {heavy};}}}} int main(){{return f(0);}}");
    assert!(lower(&big).unwrap_err().contains("instruction limit"));
    for s in [
        "int main(){if(true&&false){return 1;}else{return 0;}}",
        "int main(){if(!(true)){return 1;}else{return 0;}}",
        "int main(){if(true||1<2){return 1;}else{return 0;}}",
        "int main(){if(1&&2){return 1;}else{return 0;}}",
        "int main(){return 1<2&&2<3;}",
        "int main(){bool a=1<2; if(a){return 1;}else{return 0;}}",
        "int main(){if(1<2&&2<3){int a=1;return a;}else{return 0;}}",
    ] {
        assert!(lower(s).is_err(), "{s}");
    }
}
