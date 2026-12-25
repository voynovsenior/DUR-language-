#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn dynamic_checked_index_returns_option_semantics_and_runs_index_once() {
    let src="int index(int x){return x;}int f(int x){int[3] a=[10,20,42];match(array_get(a,index(x))){Option::Some(v)=>{return v;},Option::None=>{return -1;}}}int main(){return f(2);}";
    assert!(durc::next::check(src).is_ok());
    let m = ir::lower(src).unwrap();
    for (n, v) in [
        (i64::MIN, -1),
        (-1, -1),
        (0, 10),
        (1, 20),
        (2, 42),
        (3, -1),
        (i64::MAX, -1),
    ] {
        let r = vm::execute(&m, "f", &[vm::Value::Int(n)], 128, 128).unwrap();
        assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(v)));
        assert_eq!(
            r.trace
                .iter()
                .filter(|e| e.function == "index" && e.pc == 0 && e.phase == vm::Phase::Before)
                .count(),
            1
        );
    }
}
#[test]
fn bool_payload_and_first_traps_remain_typed_and_ordered() {
    let src="bool f(int x){bool[2] a=[false,true];match(array_get(a,x)){Option::None=>{return false;},Option::Some(v)=>{return v;}}}int main(){if(f(1)){return 42;}else{return 0;}}";
    let m = ir::lower(src).unwrap();
    for (i, want) in [(-1, false), (0, false), (1, true), (2, false)] {
        assert_eq!(
            vm::execute(&m, "f", &[vm::Value::Int(i)], 128, 0)
                .unwrap()
                .outcome,
            vm::Outcome::Value(vm::Value::Bool(want))
        );
    }
    let src="int index(int x){return 1/x;}int f(int x){int[2] a=[9223372036854775807+1,1];match(array_get(a,index(x))){Option::Some(v)=>{return v;},Option::None=>{return 42;}}}int main(){return f(1);}";
    let m = ir::lower(src).unwrap();
    let r = vm::execute(&m, "f", &[vm::Value::Int(0)], 128, 128).unwrap();
    assert!(matches!(r.outcome,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::Overflow));
    assert!(r.trace.iter().all(|e| e.function != "index"));
}
#[test]
fn unsafe_or_out_of_profile_access_refused() {
    for s in ["int f(int x){int[2] a=[1,2];return a[x];}int main(){return f(1);}","int main(){int[2] a=[1,2];match(array_get(a,true)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}","int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{return v;}}}","int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{return v;},_=>{return 0;}}}","int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{return v;},Option::None=>{return true;}}}","int main(){int[9] a=[1,2,3,4,5,6,7,8,9];match(array_get(a,0)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}"] {assert!(ir::lower(s).is_err(),"{s}");}
}
