#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn signed_literal_match_eager_once_and_lazy_arm() {
    let source="int scrut(int n){return n;}int choose(int n){match(scrut(n)){ -9223372036854775808=>{return 42;}, -1=>{return 41;}, 0=>{return 1/0;}, _=>{return 7;}}}int main(){return choose(-1);}";
    assert!(durc::next::check(source).is_err()); // opt-in Genesis only
    let m = ir::lower(source).unwrap();
    let f = m.functions.iter().find(|f| f.name == "choose").unwrap();
    assert_eq!(
        f.ops
            .iter()
            .filter(|op| matches!(op, ir::Op::Call(_)))
            .count(),
        1
    );
    for (n, result) in [(i64::MIN, 42), (-1, 41), (99, 7)] {
        let r = vm::execute(&m, "choose", &[vm::Value::Int(n)], 128, 128).unwrap();
        assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(result)));
        assert_eq!(
            r.trace
                .iter()
                .filter(|e| e.function == "scrut" && e.pc == 0 && e.phase == vm::Phase::Before)
                .count(),
            1
        );
    }
    let r = vm::execute(&m, "choose", &[vm::Value::Int(0)], 128, 0).unwrap();
    assert!(matches!(r.outcome,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::DivisionByZero));
}
#[test]
fn match_invalid_patterns_and_scopes_refused() {
    for s in [
        "int main(){match(1){1=>{return 1;}}}",
        "int main(){match(1){1=>{return 1;},1=>{return 2;},_=>{return 3;}}}",
        "int main(){match(1){0=>{return 1;},-0=>{return 2;},_=>{return 3;}}}",
        "int main(){match(1){1=>{return 1;},_=>{return 3;},2=>{return 2;}}}",
        "int main(){match(true){1=>{return 1;},_=>{return 3;}}}",
        "int main(){match(1){1=>{int a=1;return a;},_=>{return 3;}}}",
        "int main(){if(true){match(1){1=>{return 1;},_=>{return 3;}}}else{return 0;}}",
    ] {
        assert!(ir::lower(s).is_err(), "{s}");
    }
}
