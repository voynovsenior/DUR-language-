#![forbid(unsafe_code)]
use durc::next::genesis::{lower, Op};
use durc::next::genesis_shield::{plan, Plan, CAPABILITIES, EFFECTS};

const SOURCE: &str = "
int leaf(int a) { return a*a; }
int mid(int a) { int b=leaf(a); return b+leaf(a); }
int main() { int x=mid(2); if(x<0){return leaf(x);}else{return x;} }
int unrelated(int a) { int b=1; int c=2; int d=3; return a+(b+(c+d)); }
";

#[test]
fn conservative_bound_covers_repeated_and_lazy_calls() {
    let m = lower(SOURCE).unwrap();
    let p = plan(&m, "main").unwrap();
    assert_eq!(
        p,
        Plan {
            max_fuel: 28,
            max_call_depth: 3,
            max_frame_stack: 2,
            max_frame_locals: 1,
        }
    );
    assert_eq!(plan(&m, "mid").unwrap().max_fuel, 13);
    assert_eq!(plan(&m, "unrelated").unwrap().max_frame_locals, 3);
    assert_eq!(plan(&m, "unrelated").unwrap().max_frame_stack, 4);
    assert!(p.require_budget(28).is_ok());
    assert!(p.require_budget(27).is_err());
    assert!(p.require_budget(0).is_err());
    assert!(plan(&m, "missing").is_err());
    assert!(EFFECTS.is_empty() && CAPABILITIES.is_empty());
}

#[test]
fn rejects_mutated_ir_before_planning() {
    let good = lower("int main(){return 42;}").unwrap();
    for ops in [
        vec![],
        vec![Op::Arg(9)],
        vec![Op::Call(0)],
        vec![Op::Bind(0)],
        vec![Op::Const(0), Op::Const(1)],
        vec![Op::Local(9)],
    ] {
        let mut bad = good.clone();
        bad.functions[0].ops = ops;
        assert!(plan(&bad, "main").is_err());
    }
}

#[test]
fn bound_counts_nullary_calls_and_boolean_slot() {
    let m = lower("int val(){return 5;} int main(){if(val()<val()){return 1;}else{return 2;}}")
        .unwrap();
    let p = plan(&m, "main").unwrap();
    assert_eq!(p.max_fuel, 10);
    assert_eq!(p.max_call_depth, 2);
    assert_eq!(p.max_frame_stack, 2);
    assert_eq!(p.max_frame_locals, 0);
}

#[test]
fn actual_vm_execution_never_exceeds_plan() {
    use durc::next::genesis_vm::{execute, Outcome, TrapKind};
    let m = lower(SOURCE).unwrap();
    let p = plan(&m, "main").unwrap();
    let report = execute(&m, "main", &[], p.max_fuel, 64).unwrap();
    assert_eq!(report.outcome, Outcome::Value(8));
    assert_eq!(report.fuel_used, 22);
    assert!(report.fuel_used <= p.max_fuel);
    assert!(!report.trace_truncated);
    for event in &report.trace {
        assert!(event.depth <= p.max_call_depth);
        assert!(event.stack.len() <= p.max_frame_stack);
        assert!(event.locals.len() <= p.max_frame_locals);
    }
    let starved = execute(&m, "main", &[], 21, 64).unwrap();
    assert!(matches!(starved.outcome, Outcome::Trap(t) if t.kind == TrapKind::FuelExhausted));
    assert_eq!(starved.fuel_used, 21);

    let m = lower("int main(){return 0;} int square(int a){return a*a;} int pick(int a,int b){if(a<b){return square(a);}else{return square(b);}}").unwrap();
    let p = plan(&m, "pick").unwrap();
    let values = [
        i64::MIN,
        i64::MIN + 1,
        -3_037_000_500,
        -1,
        0,
        1,
        3_037_000_500,
        i64::MAX - 1,
        i64::MAX,
    ];
    let mut traps = 0;
    for a in values {
        for b in values {
            let report = execute(&m, "pick", &[a, b], p.max_fuel, 64).unwrap();
            assert!(report.fuel_used <= p.max_fuel);
            assert!(!report.trace_truncated);
            for event in &report.trace {
                assert!(event.depth <= p.max_call_depth);
                assert!(event.stack.len() <= p.max_frame_stack);
                assert!(event.locals.len() <= p.max_frame_locals);
            }
            match report.outcome {
                Outcome::Value(value) => assert_eq!(a.min(b).checked_mul(a.min(b)), Some(value)),
                Outcome::Trap(t) => {
                    assert_eq!(t.kind, TrapKind::Overflow);
                    assert!(a.min(b).checked_mul(a.min(b)).is_none());
                    traps += 1;
                }
            }
        }
    }
    assert!(traps > 0);
}
