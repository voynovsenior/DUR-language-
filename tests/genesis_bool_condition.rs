use durc::next::genesis::{decode, lower, Op};
use durc::next::genesis_shield::plan;
use durc::next::genesis_vm::{execute, Outcome, TrapKind};

#[test]
fn literal_exact_wire_minimum_profile_and_fuel() {
    for (text, word, expected) in [("true", 0, 3), ("false", 1, 4)] {
        let source = format!("int main(){{if({text}){{return 3;}}else{{return 4;}}}}");
        let m = lower(&source).unwrap();
        assert_eq!(
            m.functions[0].ops,
            [
                Op::Const(0),
                Op::Const(word),
                Op::Eq,
                Op::BranchFalse(6),
                Op::Const(3),
                Op::Ret,
                Op::Const(4),
                Op::Ret
            ]
        );
        let w = m.encode();
        assert!(w.starts_with("DURIR 3 i64-checked\n"));
        assert_eq!(decode(&w).unwrap(), m);
        let r = execute(&m, "main", &[], 6, 100).unwrap();
        assert_eq!(r.outcome, Outcome::Value(expected));
        assert_eq!(r.fuel_used, 6);
        assert!(r.trace.iter().filter(|e| e.op == Op::Eq).count() == 2);
        let Outcome::Trap(t) = execute(&m, "main", &[], 5, 0).unwrap().outcome else {
            panic!()
        };
        assert_eq!(t.kind, TrapKind::FuelExhausted);
        assert_eq!(plan(&m, "main").unwrap().max_fuel, 8);
    }
}

#[test]
fn literal_logic_keeps_lazy_paths_and_original_location() {
    for (cond, answer) in [
        ("false&&1/0>0", 4),
        ("true||1/0>0", 3),
        ("!false||1/0>0", 3),
        ("!(true&&false) || 1/0>0", 3),
    ] {
        let source = format!("int main(){{if({cond}){{return 3;}}else{{return 4;}}}}");
        let m = lower(&source).unwrap();
        assert!(m.encode().starts_with("DURIR 5 "));
        let r = execute(&m, "main", &[], 100, 100).unwrap();
        assert_eq!(r.outcome, Outcome::Value(answer));
        assert!(!r.trace.iter().any(|e| e.op == Op::Div));
        let (start, end) = m.functions[0].span;
        assert_eq!(
            &source[start as usize..end as usize],
            format!("{cond}){{return 3;}}else{{return 4")
        );
    }
    for cond in ["true&&1/0>0", "false||1/0>0"] {
        let m = lower(&format!(
            "int main(){{if({cond}){{return 3;}}else{{return 4;}}}}"
        ))
        .unwrap();
        let r = execute(&m, "main", &[], 7, 100).unwrap();
        let Outcome::Trap(t) = r.outcome else {
            panic!()
        };
        assert_eq!(t.kind, TrapKind::DivisionByZero);
        assert_eq!(r.fuel_used, 7);
    }
    let m = lower("int main(){if(!(true)){return 8;}else{return 9;}}").unwrap();
    assert_eq!(m.functions[0].ops[4], Op::Const(9));
    assert_eq!(
        execute(&m, "main", &[], 6, 0).unwrap().outcome,
        Outcome::Value(9)
    );
}

#[test]
fn unsupported_dead_source_and_general_boolean_values_stay_rejected() {
    for s in [
        "int main(){return true;}",
        "bool helper(){return true;} int main(){return 0;}",
        "int helper(bool x){if(x){return 1;}else{return 0;}} int main(){return helper(true);}",
        "int main(){bool x=true;if(x){return 1;}else{return 0;}}",
        "int main(){if(true==false){return 1;}else{return 0;}}",
        "int main(){if(true||true==false){return 1;}else{return 0;}}",
        "int main(){if(false&&1){return 1;}else{return 0;}}",
        "int main(){if(true){return 1;}else{int x=2;return x;}}",
        "int main(){if(false){int x=1;return x;}else{return 0;}}",
        "int main(){if(false){return 1;}return 0;}",
    ] {
        assert!(lower(s).is_err(), "{s}");
    }
}

#[test]
fn literal_only_conditions_remain_depth_and_size_bounded() {
    let source = |n: usize| {
        let cond = std::iter::repeat_n("true", n)
            .collect::<Vec<_>>()
            .join(" && ");
        format!("int main(){{if({cond}){{return 1;}}else{{return 0;}}}}")
    };
    assert!(lower(&source(16)).is_ok());
    assert!(lower(&source(17)).is_err());
    let cond = std::iter::repeat_n("(true||false)", 6)
        .collect::<Vec<_>>()
        .join("&&");
    let heavy = std::iter::repeat_n("1", 40).collect::<Vec<_>>().join("+");
    let big = format!("int main(){{if({cond}){{return {heavy};}}else{{return {heavy};}}}}");
    assert!(lower(&big).unwrap_err().contains("instruction limit"));
}
