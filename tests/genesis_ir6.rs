use durc::next::genesis::{decode, lower, Op};
use durc::next::genesis_shield::plan;
use durc::next::genesis_vm::{execute, Outcome, TrapKind};

const SOURCE: &str = "int and_bits(int a,int b){return a&b;} int or_bits(int a,int b){return a|b;} int xor_bits(int a,int b){return a^b;} int complement(int a){return ~a;} int main(){return ~(7&3)|2^1;}";

fn wire(ops: &str) -> String {
    format!("DURIR 6 i64-checked\nfn main 0 1\n{ops}end\n")
}

#[test]
fn canonical_wire_and_minimum_version() {
    let m = lower(SOURCE).unwrap();
    let w = m.encode();
    assert!(w.starts_with("DURIR 6 i64-checked\n"));
    assert_eq!(decode(&w).unwrap(), m);
    assert_eq!(m.functions[0].ops, [Op::Arg(0), Op::Arg(1), Op::BitAnd]);
    assert!(w.contains("arg 0\nbitnot\nend\n"));
    assert!(w.contains("arg 0\narg 1\nbitor\nend\n"));
    assert!(w.contains("arg 0\narg 1\nbitxor\nend\n"));
    for n in 1..=5 {
        assert!(decode(&w.replacen("DURIR 6", &format!("DURIR {n}"), 1)).is_err());
    }
    for (i, s) in [
        "int main(){return 4;}",
        "int main(){int a=4;return a;}",
        "int main(){if(1<2){return 3;}else{return 4;}}",
        "int main(){if(1<2){if(2<3){return 4;}else{return 5;}}else{return 6;}}",
        "int main(){return 7%3;}",
    ]
    .iter()
    .enumerate()
    {
        let version = format!("DURIR {}", i + 1);
        let old = lower(s).unwrap().encode();
        assert!(old.starts_with(&version));
        assert_eq!(decode(&old).unwrap().encode(), old);
        assert!(decode(&old.replacen(&version, "DURIR 6", 1)).is_err());
    }
}

fn independent_bits(mut a: u64, mut b: u64, name: &str) -> i64 {
    let mut result = 0u64;
    for position in 0..64 {
        let x = a % 2;
        let y = b % 2;
        let one = match name {
            "and_bits" => x == 1 && y == 1,
            "or_bits" => x == 1 || y == 1,
            "xor_bits" => x != y,
            "complement" => x == 0,
            _ => panic!(),
        };
        if one {
            result += 1u64 << position;
        }
        a /= 2;
        b /= 2;
    }
    result as i64
}

#[test]
fn bitwise_matches_independent_unsigned_digit_oracle() {
    let m = lower(SOURCE).unwrap();
    let values = [
        i64::MIN,
        i64::MIN + 1,
        -0x5555_5555_5555_5555,
        -257,
        -2,
        -1,
        0,
        1,
        2,
        255,
        256,
        0x5555_5555_5555_5555,
        i64::MAX - 1,
        i64::MAX,
    ];
    for a in values {
        for b in values {
            for name in ["and_bits", "or_bits", "xor_bits"] {
                let report = execute(&m, name, &[a, b], 3, 6).unwrap();
                assert_eq!(report.fuel_used, 3);
                assert_eq!(
                    report.outcome,
                    Outcome::Value(independent_bits(a as u64, b as u64, name))
                );
            }
        }
        let report = execute(&m, "complement", &[a], 2, 4).unwrap();
        assert_eq!(report.fuel_used, 2);
        assert_eq!(
            report.outcome,
            Outcome::Value(independent_bits(a as u64, 0, "complement"))
        );
    }
}

#[test]
fn malformed_stack_and_unsupported_source_fail_closed() {
    for s in [
        "bitnot\n",
        "bitand\n",
        "const 1\nbitor\n",
        "const 1\nbitxor\n",
        "const 1\nconst 2\nbitnot\n",
        "const 1\nconst 2\nlt\nbitnot\n",
        "const 1\nconst 2\nshl\n",
        "const 1\nBITNOT\n",
    ] {
        assert!(decode(&wire(s)).is_err(), "{s:?}");
    }
    for s in [
        "int main(){mut int a=1;a&=3;return a;}",
        "int main(){return ~true;}",
    ] {
        assert!(lower(s).is_err(), "{s}");
    }
}

#[test]
fn integrates_nested_lazy_call_and_resource_bounds() {
    let m=lower("int f(int x,int y){int a=x^y;if(a<0){if(x==0){return 3/0;}else{return ~a;}}else{return x&y;}} int main(){return f(-1,1);}").unwrap();
    assert!(m.encode().starts_with("DURIR 6 "));
    let p = plan(&m, "main").unwrap();
    assert_eq!(p.max_call_depth, 2);
    assert_eq!(p.max_frame_locals, 1);
    let r = execute(&m, "main", &[], p.max_fuel, 100).unwrap();
    assert_eq!(r.outcome, Outcome::Value(1));
    assert!(r.fuel_used <= p.max_fuel);
    let Outcome::Trap(t) = execute(&m, "main", &[], r.fuel_used - 1, 0)
        .unwrap()
        .outcome
    else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::FuelExhausted);
    let Outcome::Trap(t) = execute(&m, "f", &[0, -1], 100, 0).unwrap().outcome else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::DivisionByZero);
}

#[test]
fn shifts_now_require_ir7_not_ir6() {
    for source in ["int main(){return 1<<2;}", "int main(){return -1>>1;}"] {
        let m = lower(source).unwrap();
        assert!(m.encode().starts_with("DURIR 7 "));
        assert!(decode(&m.encode().replacen("DURIR 7", "DURIR 6", 1)).is_err());
    }
}
