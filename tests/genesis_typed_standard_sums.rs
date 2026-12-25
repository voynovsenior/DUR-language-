#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn local_result_dynamic_preserves_payload_types_selected_trap_and_recovery() {
    let source="int select(bool b,int x){mut Result<int,bool> r=Result<int,bool>::Err(false);if(b){r=Result<int,bool>::Ok(x+1);}else{r=Result<int,bool>::Err(true);}match(r){Result::Ok(v)=>{return v;},Result::Err(ok)=>{return pick(ok);}}}int pick(bool b){if(b){return 42;}else{return 0;}}int main(){return select(true,41);}";
    assert!(durc::next::check(source).is_ok()); // legacy source already valid
    let m = ir::lower(source).unwrap();
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    for (flag, n, expected) in [(true, 41, 42), (false, i64::MAX, 42), (true, -2, -1)] {
        let r = vm::execute(
            &m,
            "select",
            &[vm::Value::Bool(flag), vm::Value::Int(n)],
            128,
            0,
        )
        .unwrap();
        assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(expected)));
    }
    let r = vm::execute(
        &m,
        "select",
        &[vm::Value::Bool(true), vm::Value::Int(i64::MAX)],
        128,
        0,
    )
    .unwrap();
    assert!(matches!(r.outcome,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::Overflow));
}
#[test]
fn options_known_constructor_and_wrong_payload_refusals() {
    for s in ["int main(){Option<int> x=Option<int>::Some(42);match(x){Option::Some(n)=>{return n;},Option::None=>{return 1/0;}}}","int main(){Option<bool> x=Option<bool>::None;match(x){Option::Some(n)=>{return 1/0;},Option::None=>{return 42;}}}","int main(){Result<bool,int> x=Result<bool,int>::Err(42);match(x){Result::Ok(b)=>{return 0;},Result::Err(n)=>{return n;}}}"] {
        let m=ir::lower(s).unwrap();assert_eq!(vm::execute(&m,"main",&[],128,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
    }
    for s in ["int main(){Option<int> x=Option<bool>::Some(true);match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}","int main(){Option<int> x=Option<int>::None;match(x){Option::Some(n)=>{return n;}}}","int main(){Result<int,bool> x=Result<int,bool>::Ok(42);match(x){Result::Ok(n)=>{return n;},Result::Err(b)=>{return b;}}}","Option<int> f(){return Option<int>::Some(42);}int main(){Option<int> x=f();match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}","int main(){Option<Option<int>> x=Option<Option<int>>::None;match(x){_=>{return 42;}}}","int main(){mut Option<int> x=Option<int>::Some(1);match(x){_=>{return 42;}}}"] {assert!(ir::lower(s).is_err(),"{s}");}
}
