use durc::next::genesis::{decode, lower, Op};
use durc::next::genesis_vm::{execute, Outcome, Phase, TrapKind};

fn wire(ops: &str) -> String {
    format!("DURIR 7 i64-checked\nfn main 0 1\n{ops}end\n")
}

#[test]
fn canonical_shift_wire_and_profile_selection() {
    let source = "int main(){return 1<<2;}";
    let m = lower(source).unwrap();
    let w = "DURIR 7 i64-checked\nfn main 18 22\nconst 1\nconst 2\nshl\nend\n";
    assert_eq!(m.encode(), w);
    assert_eq!(decode(w).unwrap(), m);
    assert_eq!(m.functions[0].ops, [Op::Const(1), Op::Const(2), Op::Shl]);
    for n in 1..=6 {
        assert!(decode(&w.replacen("DURIR 7", &format!("DURIR {n}"), 1)).is_err());
    }
    for (i, s) in [
        "int main(){return 4;}",
        "int main(){int a=4;return a;}",
        "int main(){if(1<2){return 3;}else{return 4;}}",
        "int main(){if(1<2){if(2<3){return 4;}else{return 5;}}else{return 6;}}",
        "int main(){return 7%3;}",
        "int main(){return ~4;}",
    ]
    .iter()
    .enumerate()
    {
        let version = format!("DURIR {}", i + 1);
        let canonical = lower(s).unwrap().encode();
        assert!(canonical.starts_with(&version));
        assert_eq!(decode(&canonical).unwrap().encode(), canonical);
        assert!(decode(&canonical.replacen(&version, "DURIR 7", 1)).is_err());
    }
}

fn expected_shift(a: i64, b: i64, op: Op) -> Result<i64, TrapKind> {
    if !(0..=63).contains(&b) {
        return Err(TrapKind::InvalidShift);
    }
    let factor = 2i128.pow(b as u32);
    if op == Op::Shl {
        i64::try_from(i128::from(a) * factor).map_err(|_| TrapKind::Overflow)
    } else {
        Ok(i128::from(a).div_euclid(factor) as i64)
    }
}

#[test]
fn exhaustive_counts_and_boundaries_against_mathematical_oracle() {
    let m=lower("int left(int a,int b){return a<<b;} int right(int a,int b){return a>>b;} int main(){return 0;}").unwrap();
    assert!(m.encode().starts_with("DURIR 7 "));
    let values = [
        i64::MIN,
        i64::MIN + 1,
        -0x5555_5555_5555_5555,
        -257,
        -65,
        -3,
        -2,
        -1,
        0,
        1,
        2,
        3,
        65,
        257,
        0x5555_5555_5555_5555,
        i64::MAX - 1,
        i64::MAX,
    ];
    let counts = (0..=63).chain([i64::MIN, -65, -1, 64, 65, i64::MAX]);
    let mut cases = 0;
    for b in counts {
        for a in values {
            for (name, op) in [("left", Op::Shl), ("right", Op::Shr)] {
                let report = execute(&m, name, &[a, b], 3, 8).unwrap();
                assert_eq!(report.fuel_used, 3);
                match expected_shift(a, b, op) {
                    Ok(v) => assert_eq!(report.outcome, Outcome::Value(v), "{name} {a} {b}"),
                    Err(kind) => {
                        let Outcome::Trap(t) = report.outcome else {
                            panic!("expected trap: {name} {a} {b}")
                        };
                        assert_eq!(t.kind, kind);
                        assert_eq!(t.pc, 2);
                        let last = report.trace.last().unwrap();
                        assert_eq!((last.op, last.pc, last.phase), (op, 2, Phase::Before));
                    }
                }
                cases += 1;
            }
        }
    }
    assert_eq!(cases, 2380);
}

#[test]
fn eager_order_lazy_branches_and_fuel_are_preserved() {
    let m=lower("int badleft(){return 1/0;} int badright(){return 0>>64;} int main(){return badleft()<<badright();}").unwrap();
    let Outcome::Trap(t) = execute(&m, "main", &[], 100, 100).unwrap().outcome else {
        panic!()
    };
    assert_eq!(
        (t.kind, t.function.as_str()),
        (TrapKind::DivisionByZero, "badleft")
    );
    let m = lower("int main(){return (1<< -1) << (1/0);}").unwrap();
    let Outcome::Trap(t) = execute(&m, "main", &[], 100, 100).unwrap().outcome else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::InvalidShift);
    let m=lower("int f(int x){int a=x>>1;if(a<0){if(a==-1){return a<<63;}else{return 0<< -1;}}else{return 0;}} int main(){return f(-1);}").unwrap();
    let r = execute(&m, "main", &[], 100, 100).unwrap();
    assert_eq!(r.outcome, Outcome::Value(i64::MIN));
    let Outcome::Trap(t) = execute(&m, "main", &[], r.fuel_used - 1, 0)
        .unwrap()
        .outcome
    else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::FuelExhausted);
    assert_eq!(
        execute(&m, "f", &[i64::MAX], 100, 0).unwrap().outcome,
        Outcome::Value(0)
    );
}

#[test]
fn malformed_stack_and_unsupported_widths_fail_closed() {
    for s in [
        "shl\n",
        "shr\n",
        "const 1\nshr\n",
        "const 1\nconst 2\nshl\nconst 1\n",
        "const 1\nconst 2\nlt\nshr\n",
        "const 1\nconst 2\nSHL\n",
    ] {
        assert!(decode(&wire(s)).is_err(), "{s:?}");
    }
    for s in [
        "int main(){return true<<1;}",
        "int main(){return 1>>true;}",
        "int main(){mut int a=1;a<<=2;return a;}",
        "uint64 helper(uint64 x){return x<<1;} int main(){return 0;}",
    ] {
        assert!(lower(s).is_err(), "{s}");
    }
}
