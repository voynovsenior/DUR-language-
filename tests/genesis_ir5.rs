use durc::next::genesis::{decode, lower, Op};
use durc::next::genesis_vm::{execute, Outcome, TrapKind};

fn wire(ops: &str) -> String {
    format!("DURIR 5 i64-checked\nfn main 0 1\n{ops}end\n")
}

#[test]
fn ir5_exact_wire_and_version_is_minimal() {
    let source = "int main(){return -(7/3)+7%3;}";
    let m = lower(source).unwrap();
    let expected = vec![
        Op::Const(7),
        Op::Const(3),
        Op::Div,
        Op::Neg,
        Op::Const(7),
        Op::Const(3),
        Op::Rem,
        Op::Add,
    ];
    assert_eq!(m.functions[0].ops, expected);
    assert_eq!(m.encode(), "DURIR 5 i64-checked\nfn main 18 28\nconst 7\nconst 3\ndiv\nneg\nconst 7\nconst 3\nrem\nadd\nend\n");
    assert_eq!(decode(&m.encode()).unwrap(), m);
    for n in 1..=4 {
        assert!(decode(&m.encode().replacen("DURIR 5", &format!("DURIR {n}"), 1)).is_err());
    }
    let old_sources = [
        "int main(){return 4;}",
        "int main(){int a=4;return a;}",
        "int main(){if(1<2){return 3;}else{return 4;}}",
        "int main(){if(1<2){if(2<3){return 4;}else{return 5;}}else{return 6;}}",
    ];
    for (i, s) in old_sources.iter().enumerate() {
        let version = format!("DURIR {}", i + 1);
        let old = lower(s).unwrap().encode();
        assert!(old.starts_with(&version));
        assert!(decode(&old.replacen(&version, "DURIR 5", 1)).is_err());
    }
}

#[test]
fn two_operands_required_and_integer_result_only() {
    for op in ["div", "rem"] {
        for s in [
            format!("{op}\n"),
            format!("const 1\n{op}\n"),
            format!("const 1\nconst 2\n{op}\n{op}\n"),
            format!("const 1\nconst 2\n{op}\nconst 1\n"),
            format!("const 1\nconst 2\nlt\n{op}\n"),
        ] {
            assert!(decode(&wire(&s)).is_err(), "{s:?}");
        }
        let good = wire(&format!("const 1\nconst 2\n{op}\n"));
        assert!(decode(&good).is_ok());
        assert!(decode(&good.replace(op, &op.to_uppercase())).is_err());
    }
}

#[test]
fn division_remainder_signed_boundaries_match_checked_i64() {
    let m = lower("int quotient(int a,int b){return a/b;} int remdr(int a,int b){return a%b;} int main(){return 0;}").unwrap();
    for a in [
        i64::MIN,
        i64::MIN + 1,
        -7,
        -3,
        -1,
        0,
        1,
        3,
        7,
        i64::MAX - 1,
        i64::MAX,
    ] {
        for b in [i64::MIN, -3, -2, -1, 0, 1, 2, 3, i64::MAX] {
            for (name, result) in [("quotient", a.checked_div(b)), ("remdr", a.checked_rem(b))] {
                let report = execute(&m, name, &[a, b], 3, 8).unwrap();
                assert_eq!(report.fuel_used, 3);
                match result {
                    Some(v) => assert_eq!(report.outcome, Outcome::Value(v), "{name} {a} {b}"),
                    None => {
                        let Outcome::Trap(t) = report.outcome else {
                            panic!("expected trap: {name} {a} {b}")
                        };
                        assert_eq!(t.pc, 2);
                        assert_eq!(
                            t.kind,
                            if b == 0 {
                                TrapKind::DivisionByZero
                            } else {
                                TrapKind::Overflow
                            }
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn version_five_combines_with_nested_trees_calls_and_locals() {
    let m=lower("int f(int x,int y){int a=x+1;if(a==0){return x/y;}else{if(y!=0){return a%y;}else{return 42;}}} int main(){return f(0,0);}").unwrap();
    assert!(m.encode().starts_with("DURIR 5 "));
    assert_eq!(decode(&m.encode()).unwrap(), m);
    assert_eq!(
        execute(&m, "main", &[], 100, 100).unwrap().outcome,
        Outcome::Value(42)
    );
    assert_eq!(
        execute(&m, "f", &[-5, 3], 100, 100).unwrap().outcome,
        Outcome::Value(-1)
    );
}
