#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_vm as vm};
const NESTED: &str = "int leaf(int a,int b){int x=a+b;return x*2;} int outer(int a){int saved=a+1;return saved+leaf(saved,2);} int main(){return outer(12);}";
#[test]
fn exact_nested_argument_and_operand_counts() {
    let m = ir::lower(NESTED).unwrap();
    let p = aux::plan(&m, "main").unwrap();
    assert_eq!(p.max_live_scalar_slots, 8);
    assert!(p.require_slot_budget(7).is_err());
    let r = vm::execute_with_slot_budget(&m, "main", &[], 100, 8).unwrap();
    assert_eq!(r.static_bound, 8);
    assert_eq!(r.peak_slots, 8);
    assert_eq!(r.report, vm::execute(&m, "main", &[], 100, 0).unwrap());
    assert_eq!(r.report.outcome, vm::Outcome::Value(vm::Value::Int(43)));
    assert!(vm::execute_with_slot_budget(&m, "main", &[], 100, 7).is_err());
    let r =
        vm::execute_with_slot_budget(&m, "leaf", &[vm::Value::Int(1), vm::Value::Int(2)], 100, 5)
            .unwrap();
    assert_eq!((r.static_bound, r.peak_slots), (5, 5));
}
#[test]
fn selected_lazy_paths_traps_and_fuel_are_bounded() {
    let m = ir::lower("int leaf(int x){int a=x+1;int b=a+2;return a+b;} int f(bool b,int x){if(b){return x;}else{return leaf(x)+10;}} int main(){return f(true,42);}").unwrap();
    let p = aux::plan(&m, "f").unwrap();
    for flag in [true, false] {
        for val in [i64::MIN, -100, 0, 42, i64::MAX] {
            for fuel in [0, 1, 3, 100] {
                let args = [vm::Value::Bool(flag), vm::Value::Int(val)];
                let r = vm::execute_with_slot_budget(&m, "f", &args, fuel, p.max_live_scalar_slots)
                    .unwrap();
                assert_eq!(r.report, vm::execute(&m, "f", &args, fuel, 0).unwrap());
                assert!(r.peak_slots <= p.max_live_scalar_slots);
            }
        }
    }
    let lazy = vm::execute_with_slot_budget(
        &m,
        "f",
        &[vm::Value::Bool(true), vm::Value::Int(42)],
        100,
        p.max_live_scalar_slots,
    )
    .unwrap();
    let eager = vm::execute_with_slot_budget(
        &m,
        "f",
        &[vm::Value::Bool(false), vm::Value::Int(42)],
        100,
        p.max_live_scalar_slots,
    )
    .unwrap();
    assert!(lazy.peak_slots < eager.peak_slots);
}
#[test]
fn slot_bound_counts_args_and_does_not_inflate_from_unused_functions() {
    let m=ir::lower("int unused(int a,int b,int c,int d){return a+b+c+d;} bool f(bool a,bool b){return a==b;} int main(){return 42;}").unwrap();
    assert_eq!(aux::plan(&m, "main").unwrap().max_live_scalar_slots, 1);
    assert_eq!(aux::plan(&m, "f").unwrap().max_live_scalar_slots, 4);
    assert!(
        vm::execute_with_slot_budget(
            &m,
            "f",
            &[vm::Value::Bool(true), vm::Value::Bool(false)],
            100,
            3
        )
        .is_err()
    );
    assert!(vm::execute_with_slot_budget(&m, "nope", &[], 100, 100).is_err());
}
