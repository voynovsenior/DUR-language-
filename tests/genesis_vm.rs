use durc::next::genesis::{decode, lower, Op};
use durc::next::genesis_vm::{execute, Outcome, Phase, TrapKind, Value};

#[test]
fn old_profiles_exact_fuel_and_calls() {
    let m = lower("int main(){return -(2+3);}").unwrap();
    assert_eq!(
        execute(&m, "main", &[], 4, 0).unwrap().outcome,
        Outcome::Value(-5)
    );
    let r = execute(&m, "main", &[], 3, 8).unwrap();
    assert_eq!(r.fuel_used, 3);
    let Outcome::Trap(t) = r.outcome else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::FuelExhausted);
    assert_eq!(t.pc, 3);
    assert_eq!(r.trace.last().unwrap().phase, Phase::Before);
    let m = lower("int square(int x){return x*x;} int main(){int a=7;return square(a);}").unwrap();
    let r = execute(&m, "main", &[], 7, 20).unwrap();
    assert_eq!(r.outcome, Outcome::Value(49));
    assert_eq!(r.fuel_used, 7);
    assert_eq!(r.trace.len(), 14);
    assert_eq!(r.trace[6].op, Op::Call(1));
    assert_eq!(r.trace[7].depth, 2);
    assert_eq!(r.trace[13].depth, 1);
    assert_eq!(r.trace[13].stack, [Value::Int(49)]);
}

#[test]
fn lazy_branch_and_first_trap_propagation() {
    let m=lower("int h(int x){if(x==0){return 42;}else{return x*9223372036854775807;}} int main(){return h(0);}").unwrap();
    let r = execute(&m, "main", &[], 8, 100).unwrap();
    assert_eq!(r.outcome, Outcome::Value(42));
    assert_eq!(r.fuel_used, 8);
    assert!(!r.trace.iter().any(|e| e.op == Op::Mul));
    assert!(r.trace.iter().any(|e| e.stack == [Value::Bool(true)]));
    let m = lower(
        "int callee(int x,int y){return x;} int main(){return callee(9223372036854775807+1, 0);}",
    )
    .unwrap();
    let r = execute(&m, "main", &[], 100, 100).unwrap();
    let Outcome::Trap(t) = r.outcome else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::Overflow);
    assert_eq!(t.function, "main");
    assert_eq!(t.pc, 2);
    assert_eq!(r.fuel_used, 3);
    assert!(!r.trace.iter().any(|e| matches!(e.op, Op::Call(_))));
    let m = lower("int helper(int x){return -x;} int main(){return helper(-9223372036854775808);}")
        .unwrap();
    let r = execute(&m, "main", &[], 10, 20).unwrap();
    let Outcome::Trap(t) = r.outcome else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::Overflow);
    assert_eq!(t.function, "helper");
    assert_eq!(t.pc, 1);
    assert_eq!(r.fuel_used, 4);
}

#[test]
fn deterministic_trace_and_prefix_truncation() {
    let m = lower("int main(){int a=3;return a*2;}").unwrap();
    let full = execute(&m, "main", &[], 20, 4096).unwrap();
    assert_eq!(full, execute(&m, "main", &[], 20, 4096).unwrap());
    assert_eq!(full.outcome, Outcome::Value(6));
    let short = execute(&m, "main", &[], 20, 3).unwrap();
    assert_eq!(short.outcome, full.outcome);
    assert_eq!(short.trace, full.trace[..3]);
    assert!(short.trace_truncated);
    let zero = execute(&m, "main", &[], 20, 0).unwrap();
    assert!(zero.trace.is_empty() && !zero.trace_truncated);
    let r = execute(&m, "main", &[], 0, 1).unwrap();
    assert_eq!(r.fuel_used, 0);
    assert_eq!(r.trace.len(), 1);
    assert_eq!(r.trace[0].phase, Phase::Before);
    assert!(!r.trace_truncated);
}

#[test]
fn trace_snapshot_cells_have_independent_bound() {
    let mut wire = String::from("DURIR 2 i64-checked\nfn main 0 1\n");
    for i in 0..400 {
        wire.push_str(&format!("const 0\nbind {i}\n"));
    }
    wire.push_str("local 0\nend\n");
    let m = decode(&wire).unwrap();
    let r = execute(&m, "main", &[], 801, 4096).unwrap();
    assert_eq!(r.outcome, Outcome::Value(0));
    assert_eq!(r.fuel_used, 801);
    assert!(r.trace_truncated && r.trace.len() < 1602);
    assert!(
        r.trace
            .iter()
            .map(|e| e.stack.len() + e.locals.len())
            .sum::<usize>()
            <= 65536
    );
}

#[test]
fn invalid_inputs_rejected_before_execution() {
    let mut m = lower("int main(){return 1;}").unwrap();
    assert!(execute(&m, "bogus", &[], 1, 1).is_err());
    assert!(execute(&m, "main", &[1], 1, 1).is_err());
    assert!(execute(&m, "main", &[], 1_000_001, 1).is_err());
    assert!(execute(&m, "main", &[], 1, 4097).is_err());
    m.functions[0].ops = vec![Op::Arg(0)];
    assert!(execute(&m, "main", &[], 1, 1).is_err());
}
