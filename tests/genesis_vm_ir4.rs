use durc::next::genesis::{lower, Op};
use durc::next::genesis_shield::plan;
use durc::next::genesis_vm::{execute, Outcome, TrapKind};

#[test]
fn trace_and_fuel_are_path_specific_and_shield_covers_every_leaf() {
    let source = "int choose(int x){if(x<0){if(x<-10){return 9;}else{return 9223372036854775807+1;}}else{if(x>10){return 3;}else{return 4;}}} int main(){return choose(0);}";
    let m = lower(source).unwrap();
    let bound = plan(&m, "choose").unwrap();
    assert!(bound.max_fuel > 10);
    for (x, expected) in [(-11, 9), (0, 4), (11, 3)] {
        let r = execute(&m, "choose", &[x], bound.max_fuel, 4096).unwrap();
        assert_eq!(r.outcome, Outcome::Value(expected));
        let expected_fuel = if x < 0 { 11 } else { 10 };
        assert_eq!(r.fuel_used, expected_fuel);
        assert_eq!(r.trace.len(), expected_fuel as usize * 2);
        assert!(!r.trace.iter().any(|e| matches!(e.op, Op::Add)));
        assert!(!r.trace_truncated);
        let short = execute(&m, "choose", &[x], 9, 2).unwrap();
        assert_eq!(short.fuel_used, 9);
        assert!(short.trace_truncated);
        let Outcome::Trap(t) = short.outcome else {
            panic!("expected fuel trap")
        };
        assert_eq!(t.kind, TrapKind::FuelExhausted);
    }
    let r = execute(&m, "choose", &[-1], bound.max_fuel, 4096).unwrap();
    let Outcome::Trap(t) = r.outcome else {
        panic!("expected active overflow")
    };
    assert_eq!(t.kind, TrapKind::Overflow);
    assert!(r.fuel_used <= bound.max_fuel);
    assert!(r.trace.iter().any(|e| matches!(e.op, Op::Add)));
}
